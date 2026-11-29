"""Lease-fenced scheduling of eval-owned cells with durable delivery recovery."""

import logging
from copy import deepcopy
from datetime import timedelta
from functools import partial
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES as ACTIVE,
)
from onolys_eval_backend.constants import (
    HANDLER_ERROR_LIMIT,
    TICK_DELAY_S,
    TICK_LEASE_S,
)
from onolys_eval_backend.constants import (
    TERMINAL_CELL_STATES as RUN_TERMINAL,
)
from onolys_eval_backend.eval_cells import EvalCell, RouteSnapshot
from onolys_eval_backend.scheduler.plan import (
    _cell_refs,
    cell_key,
    plan_cells,
    provider_of,
    run_id_for,
)
from onolys_eval_backend.scheduler.recovery import (
    _defer_busy_tick,
    _now,
    _parse,
    _recover_cell,
    run_sweep,
)
from onolys_eval_backend.scheduler.state import (
    _cancel_cells,
    _fail_cell,
    _fold_session,
    _record_started,
    _rollup,
)

router = APIRouter()
logger = logging.getLogger(__name__)


class TickOwnershipLost(Exception):
    """A recovered tick fenced this handler; it must stop without touching any more state."""


def _isolated(
    services, doc: dict, sid: str, cells: list[dict], handler, *,
    clear_errors=True, preserve_active=False,
):
    """Run one cell's handler: an unexpected exception is logged (cell key, no payload),
    its partial changes are rolled back, and after 3 consecutive errors only that cell fails.
    Uncertain active-run reads retain their ref/slot until an actual outcome can be read.
    """
    entry = doc["sessions"][sid]
    cell = cells[entry["cursor"]]
    key = cell_key(sid, cell)
    backup = deepcopy({k: doc[k] for k in _STATE_KEYS if k in doc})
    try:
        result = handler()
    except TickOwnershipLost:
        raise
    except Exception as error:
        doc.update(backup)
        logger.exception("tick_cell_error", extra={"cell": key})
        wait = doc["cells_wait"].setdefault(key, {"internal_retries": 0})
        wait["handler_errors"] = wait.get("handler_errors", 0) + 1
        entry = doc["sessions"][sid]
        can_fail = (
            not preserve_active or not entry["active_run_id"] or isinstance(error, LookupError)
        )
        if wait["handler_errors"] >= HANDLER_ERROR_LIMIT and can_fail:
            _fail_cell(doc, entry, cell, cells, "scheduler_error")
        return None
    if clear_errors and key in doc["cells_wait"]:
        doc["cells_wait"][key].pop("handler_errors", None)
    return result


def _create(services, doc, eval_run_id, sid, cell, run_id) -> bool:
    planned = EvalCell(
        cell_id=run_id, eval_run_id=eval_run_id, sid=sid,
        engine=cell["engine"], combo_key=cell["combo_key"], repeat=cell["repeat"],
        route_snapshot=RouteSnapshot.model_validate(
            doc["saved_config"]["resolved_combos"][cell["combo_key"]]),
        git_sha=doc["engine_git_sha"],
    )
    if not services.repository.admit_cell(eval_run_id, doc["_tick_owner"], planned):
        return False
    services.queue.enqueue("cell", {"cell_id": run_id}, task_id=f"{run_id}-attempt-1")
    return True


def _fill_session(services, doc: dict, eval_run_id: str, sid: str, cells: list[dict]) -> bool:
    """Start the session's next cell if its provider has a free slot. True if a run was recorded."""
    entry = doc["sessions"][sid]
    cell = cells[entry["cursor"]]
    provider = provider_of(doc, cell)
    attempt = len(_cell_refs(entry, cell))
    run_id = run_id_for(eval_run_id, sid, cell, attempt)
    repository = services.repository
    owner = doc["_tick_owner"]
    release = partial(
        repository.release_slot, provider, run_id, eval_run_id=eval_run_id, owner=owner,
    )
    if not repository.claim_slot(
        provider, run_id, eval_run_id, services.config.max_per_provider, owner=owner,
    ):
        return False  # provider is full: this cell waits (it is not skipped), retried next tick
    try:
        admitted = _create(services, doc, eval_run_id, sid, cell, run_id)
    except Exception:
        # A created cell owns capacity even when its initial queue call failed.
        if repository.get_cell(run_id) is None:
            release()
        raise
    if not admitted:
        release()
        return False
    _record_started(entry, cell, run_id, attempt)
    return True


def _inspect_session(services, eval_run_id, doc, sid, cells):
    """Read once and adopt creation-before-save crashes before cancellation marks cells.

    The new token fences late starts by the old owner. A missing parent/run can fail this
    cell after bounded isolation; an uncertain read must preserve a known active run/slot.
    """
    entry = doc["sessions"][sid]
    cell = cells[entry["cursor"]]
    attempt = len(_cell_refs(entry, cell))
    run_id = entry["active_run_id"] or run_id_for(eval_run_id, sid, cell, attempt)
    run = services.repository.get_cell(run_id)
    if run is None:
        if entry["active_run_id"]:
            raise LookupError(run_id)
        return None
    if not entry["active_run_id"]:
        _record_started(entry, cell, run_id, attempt)
    _recover_cell(services, run)
    return run


def _holder_dead(services, owner_doc: dict | None, run_id: str) -> bool:
    if owner_doc is None or owner_doc.get("status") not in ACTIVE:
        return True
    cell = services.repository.get_cell(run_id)
    return cell is not None and cell.status in RUN_TERMINAL


def sweep_slots(services, doc: dict, eval_run_id: str) -> None:
    """Crash recovery: drop holders whose cell is terminal or whose eval run is gone/over."""
    repository = services.repository
    for provider in sorted({provider_of(doc, c) for c in plan_cells(doc)}):
        for run_id, owner in repository.get_slots(provider).get("holders", {}).items():
            try:
                owner_doc = doc if owner == eval_run_id else repository.get_run(owner)
                dead = _holder_dead(services, owner_doc, run_id)
            except LookupError:
                dead = True  # the owning session was removed: no cell can still be active
            except Exception:
                logger.exception("tick_slot_lookup_error", extra={"run_id": run_id})
                continue  # one unreadable holder must not stop unrelated providers/sessions
            if dead:
                repository.release_slot(provider, run_id)


_STATE_KEYS = (
    "sessions", "cells_wait", "usage", "cost_usd_est", "unpriced_units", "completed_units",
    "done_units", "failed_units", "cancelled_units", "skipped_units", "status",
    )


def _save(services, eval_run_id: str, doc: dict) -> None:
    updates = {k: doc[k] for k in _STATE_KEYS if k in doc}
    if "finished_at" in doc:
        updates["finished_at"] = doc["finished_at"]
    if not services.repository.save_tick(eval_run_id, doc["_tick_owner"], updates):
        raise TickOwnershipLost()


def run_tick(services, eval_run_id: str, n: int, *, continuation_key: str | None = None) -> str:
    """One round; busy delivery queues a durable timer beyond the current owner's lease."""
    repository = services.repository
    doc = repository.get_run(eval_run_id)
    if doc is None or doc.get("status") not in ACTIVE:
        return "noop"
    if doc.get("tick_seq") != n:
        # Its predecessor enqueues first and may not yet have advanced the sequence.
        if n == doc.get("tick_seq", 0) + 1:
            return _defer_busy_tick(services, eval_run_id, doc)
        return "noop"
    lease_until = _parse(doc.get("tick_lease_until"))
    if doc.get("tick_owner") and lease_until and lease_until > _now():
        return _defer_busy_tick(services, eval_run_id, doc)
    # Recovery needs a distinct successor name: its normal name may already be consumed.
    suffix = f"-resume-{continuation_key}" if continuation_key else ""
    # Queue first: enqueue failure leaves both sequence and ownership untouched.
    services.queue.enqueue(
        "tick", {"eval_run_id": eval_run_id, "n": n + 1}, delay_seconds=TICK_DELAY_S,
        task_id=f"{eval_run_id}-tick-{n + 1}{suffix}",
    )
    owner = uuid4().hex
    now = _now()
    claimed = repository.claim_tick(
        eval_run_id, n, now.isoformat(), owner, (now + timedelta(seconds=TICK_LEASE_S)).isoformat(),
    )
    if claimed != "claimed":
        if claimed == "busy":
            return _defer_busy_tick(services, eval_run_id, repository.get_run(eval_run_id) or doc)
        return claimed
    doc = repository.get_run(eval_run_id)
    doc["_tick_owner"] = owner
    try:
        _run_owned_tick(services, eval_run_id, doc)
    except TickOwnershipLost:
        return "noop"
    finally:
        repository.release_tick(eval_run_id, owner)
    return "ran"


def _cancel_latest(services, eval_run_id, doc, cells):
    latest = services.repository.get_run(eval_run_id) or {}
    if latest.get("tick_owner") != doc["_tick_owner"]:
        raise TickOwnershipLost()
    if latest.get("cancel_requested"):
        doc["cancel_requested"] = True
        doc["cancelled_at"] = latest.get("cancelled_at")
        _cancel_cells(doc, cells)
        return True
    return False


def _run_owned_tick(services, eval_run_id, doc):
    cells = plan_cells(doc)
    if doc["status"] == "queued":
        doc["status"] = "running"

    # Inspect each cell in isolation before sorting terminal outcomes by ended time. Failed
    # lookups skip all later handling of that session this tick (one error budget increment).
    terminal = []
    unreadable = doc["_unreadable_sessions"] = set()
    checked = doc["_checked_runs"] = {}
    for sid in doc["sessions"]:
        entry = doc["sessions"][sid]
        if entry["cursor"] >= len(cells):
            continue
        result = []
        _isolated(
            services, doc, sid, cells,
            lambda sid=sid, result=result: result.append(
                _inspect_session(services, eval_run_id, doc, sid, cells)
            ),
            clear_errors=False, preserve_active=True,
        )
        if not result:
            unreadable.add(sid)
            continue
        run = result[0]
        if run is not None:
            checked[run.cell_id] = run
            if run.status in RUN_TERMINAL:
                terminal.append((run.ended or _now(), sid, run))
            else:
                cell = cells[doc["sessions"][sid]["cursor"]]
                doc["cells_wait"].get(cell_key(sid, cell), {}).pop("handler_errors", None)
    for _, sid, run in sorted(terminal, key=lambda item: (item[0], item[1])):  # by `ended`
        fold = partial(_fold_session, services, doc, sid, cells, run)
        _isolated(services, doc, sid, cells, fold)
    _save(services, eval_run_id, doc)
    sweep_slots(services, doc, eval_run_id)

    # (4) re-read cancellation before every admission; the cell transaction also checks it.
    for sid in sorted(doc["sessions"], key=lambda sid: doc["sessions"][sid]["order"]):
        if _cancel_latest(services, eval_run_id, doc, cells):
            break
        entry = doc["sessions"][sid]
        if sid in unreadable or entry["active_run_id"] or entry["cursor"] >= len(cells):
            continue
        fill = partial(_fill_session, services, doc, eval_run_id, sid, cells)
        if _isolated(services, doc, sid, cells, fill):
            _save(services, eval_run_id, doc)
    _cancel_latest(services, eval_run_id, doc, cells)
    # (5) everything terminal -> roll up; the chain ends because later ticks are no-ops
    if doc["status"] in ACTIVE:
        _rollup(doc)
    _save(services, eval_run_id, doc)
    if doc["status"] not in ACTIVE:
        sweep_slots(services, doc, eval_run_id)


def dispatch_tick(services, body: dict):
    eval_run_id, n = body.get("eval_run_id"), body.get("n")
    if not isinstance(eval_run_id, str) or not eval_run_id or not isinstance(n, int) or n < 1:
        raise HTTPException(422, "An eval run id and tick number are required.")
    if body.get("recover") is True:
        doc = services.repository.get_run(eval_run_id)
        if doc is None or doc.get("status") not in ACTIVE:
            return {"status": "ok"}
        n = doc["tick_seq"]
    run_tick(
        services, eval_run_id, n,
        continuation_key=body.get("resume_key") if body.get("recover") is True else None,
    )  # busy work has queued its own durable recovery timer
    return {"status": "ok"}


def dispatch_sweep(services, body: dict):
    cursor = body.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 4096):
        raise HTTPException(422, "Invalid sweep cursor.")
    return {"status": "ok", "scanned": run_sweep(services, cursor)}


@router.post("/tasks/tick")
def tick_task(request: Request, body: dict):
    return dispatch_tick(request.app.state.services, body)


@router.post("/tasks/sweep")
def sweep_task(request: Request, body: dict | None = None):
    return dispatch_sweep(request.app.state.services, body or {})
