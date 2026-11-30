"""Per-cell admission, inspection and slot sweeping, each isolated behind an error budget."""

import logging
from copy import deepcopy
from functools import partial

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES as ACTIVE,
)
from onolys_eval_backend.constants import (
    HANDLER_ERROR_LIMIT,
)
from onolys_eval_backend.constants import (
    TERMINAL_CELL_STATES as RUN_TERMINAL,
)
from onolys_eval_backend.eval_cells import EvalCell, RouteSnapshot
from onolys_eval_backend.scheduler.plan import (
    cell_key,
    cell_refs,
    provider_of,
    run_id_for,
)
from onolys_eval_backend.scheduler.recovery import (
    recover_cell,
    utc_now,
)
from onolys_eval_backend.scheduler.state import (
    STATE_KEYS,
    fail_cell,
    record_started,
)

logger = logging.getLogger(__name__)


class TickOwnershipLost(Exception):
    """A recovered tick fenced this handler; it must stop without touching any more state."""


def isolated(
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
    backup = deepcopy({k: doc[k] for k in STATE_KEYS if k in doc})
    try:
        result = handler()
    except TickOwnershipLost:
        raise
    except Exception as error:
        doc.update(backup)
        logger.exception("tick_cell_error", extra={"json_fields": {"cell": key}})
        wait = doc["cells_wait"].setdefault(key, {"internal_retries": 0})
        wait["handler_errors"] = wait.get("handler_errors", 0) + 1
        entry = doc["sessions"][sid]
        can_fail = (
            not preserve_active or not entry["active_run_id"] or isinstance(error, LookupError)
        )
        if wait["handler_errors"] >= HANDLER_ERROR_LIMIT and can_fail:
            fail_cell(doc, entry, cell, cells, "scheduler_error")
        return None
    if clear_errors and key in doc["cells_wait"]:
        doc["cells_wait"][key].pop("handler_errors", None)
    return result


def _create(services, doc, eval_run_id, sid, cell, run_id) -> bool:
    planned = EvalCell(
        cell_id=run_id, eval_run_id=eval_run_id, sid=sid,
        engine=cell["engine"], combo_key=cell["combo_key"], repeat=cell["repeat"],
        route_snapshot=RouteSnapshot.model_validate(doc["route_snapshot"]),
        git_sha=doc["engine_git_sha"],
    )
    if not services.repository.admit_cell(eval_run_id, doc["_tick_owner"], planned):
        return False
    services.queue.enqueue("cell", {"cell_id": run_id}, task_id=f"{run_id}-attempt-1")
    logger.info("cell_admitted", extra={"json_fields": {
        "run_id": run_id, "eval_run_id": eval_run_id}})
    return True


def fill_session(services, doc: dict, eval_run_id: str, sid: str, cells: list[dict]) -> bool:
    """Start the session's next cell if its provider has a free slot. True if a run was recorded."""
    entry = doc["sessions"][sid]
    cell = cells[entry["cursor"]]
    provider = provider_of(doc)
    attempt = len(cell_refs(entry, cell))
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
    record_started(entry, cell, run_id, attempt)
    return True


def inspect_session(services, eval_run_id, doc, sid, cells):
    """Read once and adopt creation-before-save crashes before cancellation marks cells.

    The new token fences late starts by the old owner. A missing parent/run can fail this
    cell after bounded isolation; an uncertain read must preserve a known active run/slot.
    """
    entry = doc["sessions"][sid]
    cell = cells[entry["cursor"]]
    attempt = len(cell_refs(entry, cell))
    run_id = entry["active_run_id"] or run_id_for(eval_run_id, sid, cell, attempt)
    run = services.repository.get_cell(run_id)
    if run is not None and run.status == "pending" and doc.get("cancel_requested"):
        run = services.repository.cancel_pending_cell(run_id, utc_now())
    if run is None:
        if entry["active_run_id"]:
            raise LookupError(run_id)
        return None
    if not entry["active_run_id"]:
        record_started(entry, cell, run_id, attempt)
    recover_cell(services, run)
    return run


def _holder_dead(services, owner_doc: dict | None, run_id: str) -> bool:
    if owner_doc is None or owner_doc.get("status") not in ACTIVE:
        return True
    cell = services.repository.get_cell(run_id)
    return cell is not None and cell.status in RUN_TERMINAL


def sweep_slots(services, doc: dict, eval_run_id: str) -> None:
    """Crash recovery: drop holders whose cell is terminal or whose eval run is gone/over."""
    repository = services.repository
    for provider in [provider_of(doc)]:
        for run_id, owner in repository.get_slots(provider).get("holders", {}).items():
            try:
                owner_doc = doc if owner == eval_run_id else repository.get_run(owner)
                dead = _holder_dead(services, owner_doc, run_id)
            except LookupError:
                dead = True  # the owning session was removed: no cell can still be active
            except Exception:
                logger.exception(
                    "tick_slot_lookup_error", extra={"json_fields": {"run_id": run_id}}
                )
                continue  # one unreadable holder must not stop unrelated providers/sessions
            if dead:
                repository.release_slot(provider, run_id)
