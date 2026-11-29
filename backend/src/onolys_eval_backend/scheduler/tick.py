"""One lease-fenced scheduling round over an eval run."""

from datetime import timedelta
from functools import partial
from uuid import uuid4

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES as ACTIVE,
)
from onolys_eval_backend.constants import (
    TERMINAL_CELL_STATES as RUN_TERMINAL,
)
from onolys_eval_backend.constants import (
    TICK_DELAY_S,
    TICK_LEASE_S,
)
from onolys_eval_backend.scheduler.admission import (
    TickOwnershipLost,
    fill_session,
    inspect_session,
    isolated,
    sweep_slots,
)
from onolys_eval_backend.scheduler.plan import (
    cell_key,
    plan_cells,
)
from onolys_eval_backend.scheduler.recovery import (
    defer_busy_tick,
    parse_stamp,
    utc_now,
)
from onolys_eval_backend.scheduler.state import (
    STATE_KEYS,
    cancel_cells,
    fold_session,
    rollup,
)


def _save(services, eval_run_id: str, doc: dict) -> None:
    updates = {k: doc[k] for k in STATE_KEYS if k in doc}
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
            return defer_busy_tick(services, eval_run_id, doc)
        return "noop"
    lease_until = parse_stamp(doc.get("tick_lease_until"))
    if doc.get("tick_owner") and lease_until and lease_until > utc_now():
        return defer_busy_tick(services, eval_run_id, doc)
    # Recovery needs a distinct successor name: its normal name may already be consumed.
    suffix = f"-resume-{continuation_key}" if continuation_key else ""
    # Queue first: enqueue failure leaves both sequence and ownership untouched.
    services.queue.enqueue(
        "tick", {"eval_run_id": eval_run_id, "n": n + 1}, delay_seconds=TICK_DELAY_S,
        task_id=f"{eval_run_id}-tick-{n + 1}{suffix}",
    )
    owner = uuid4().hex
    now = utc_now()
    claimed = repository.claim_tick(
        eval_run_id, n, now.isoformat(), owner, (now + timedelta(seconds=TICK_LEASE_S)).isoformat(),
    )
    if claimed != "claimed":
        if claimed == "busy":
            return defer_busy_tick(services, eval_run_id, repository.get_run(eval_run_id) or doc)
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
        cancel_cells(doc, cells)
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
        isolated(
            services, doc, sid, cells,
            lambda sid=sid, result=result: result.append(
                inspect_session(services, eval_run_id, doc, sid, cells)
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
                terminal.append((run.ended or utc_now(), sid, run))
            else:
                cell = cells[doc["sessions"][sid]["cursor"]]
                doc["cells_wait"].get(cell_key(sid, cell), {}).pop("handler_errors", None)
    for _, sid, run in sorted(terminal, key=lambda item: (item[0], item[1])):  # by `ended`
        fold = partial(fold_session, services, doc, sid, cells, run)
        isolated(services, doc, sid, cells, fold)
    _save(services, eval_run_id, doc)
    sweep_slots(services, doc, eval_run_id)

    # (4) re-read cancellation before every admission; the cell transaction also checks it.
    for sid in sorted(doc["sessions"], key=lambda sid: doc["sessions"][sid]["order"]):
        if _cancel_latest(services, eval_run_id, doc, cells):
            break
        entry = doc["sessions"][sid]
        if sid in unreadable or entry["active_run_id"] or entry["cursor"] >= len(cells):
            continue
        fill = partial(fill_session, services, doc, eval_run_id, sid, cells)
        if isolated(services, doc, sid, cells, fill):
            _save(services, eval_run_id, doc)
    _cancel_latest(services, eval_run_id, doc, cells)
    # (5) everything terminal -> roll up; the chain ends because later ticks are no-ops
    if doc["status"] in ACTIVE:
        rollup(doc)
    _save(services, eval_run_id, doc)
    if doc["status"] not in ACTIVE:
        sweep_slots(services, doc, eval_run_id)
