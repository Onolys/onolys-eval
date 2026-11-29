"""Durable repair tasks for stale group ticks and expired native cell leases."""
import hashlib
import logging
import math
from datetime import UTC, datetime

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES as ACTIVE,
)
from onolys_eval_backend.constants import (
    STALE_TICK_S,
    SWEEP_PAGE_SIZE,
    TICK_DELAY_S,
)

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    """Tests replace this (fake clock)."""
    return datetime.now(UTC)


def parse_stamp(stamp: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        return None


def recover_cell(services, cell):
    """A consumed task name cannot repair a crash; each stale lease gets a new name."""
    now = utc_now()
    expired = cell.status == "running" and cell.lease_until and cell.lease_until <= now
    stalled = cell.status == "pending" and (now - cell.created_at).total_seconds() >= STALE_TICK_S
    if expired or stalled:
        epoch = int(now.timestamp() // STALE_TICK_S)
        services.queue.enqueue(
            "cell", {"cell_id": cell.cell_id},
            task_id=f"{cell.cell_id}-attempt-{cell.attempt + 1}-recover-{epoch}",
        )


def defer_busy_tick(services, eval_run_id, doc):
    """Durably continue past the queue's two-attempt budget before acknowledging busy work.

    One named timer per live owner fires after its lease, even if that owner dies. If a
    successor arrives before its predecessor claimed ownership, use a short timed probe.
    Recovery resolves the CURRENT sequence on delivery, avoiding an already-consumed task id.
    """
    now = utc_now()
    lease = parse_stamp(doc.get("tick_lease_until"))
    if doc.get("tick_owner") and lease and lease > now:
        delay = math.ceil((lease - now).total_seconds()) + 1
        suffix = doc["tick_owner"]
    else:
        delay = TICK_DELAY_S
        suffix = str(int(now.timestamp() * 1_000_000))
    services.queue.enqueue(
        "tick", {"eval_run_id": eval_run_id, "n": doc["tick_seq"],
                 "recover": True, "resume_key": suffix},
        delay_seconds=delay, task_id=f"{eval_run_id}-tick-recover-{suffix}",
    )
    return "busy"


def ensure_tick(services, eval_run_id: str, doc: dict) -> bool:
    """Safety net for `GET /v1/runs/{id}`: re-enqueue the current tick if the chain stalled."""
    if doc.get("status") not in ACTIVE:
        return False
    last = doc.get("last_tick_at") or doc.get("created_at")
    try:
        age = (utc_now() - datetime.fromisoformat(last)).total_seconds()
    except (TypeError, ValueError):
        return False
    if age < STALE_TICK_S:
        return False
    epoch = int(utc_now().timestamp() // STALE_TICK_S)
    services.queue.enqueue(
        "tick", {"eval_run_id": eval_run_id, "n": doc["tick_seq"],
                 "recover": True, "resume_key": f"watchdog-{epoch}"},
        task_id=f"{eval_run_id}-tick-{doc['tick_seq']}-r{epoch}",
    )
    return True


def run_sweep(services, cursor: str | None = None) -> int:
    """Queue repair for one bounded page; continue durable scans without browser reads."""
    page = services.repository.list_active_runs(limit=SWEEP_PAGE_SIZE, cursor=cursor)
    for saved in page.items:
        doc = saved.model_dump(mode="json", exclude={"id"})
        try:
            if doc["status"] == "deleting":
                from onolys_eval_backend.eval_delete import MAX_ATTEMPTS

                n = int(doc.get("delete_n") or 0) + 1
                if n <= MAX_ATTEMPTS:
                    services.queue.enqueue(
                        "delete", {"eval_run_id": saved.id, "n": n},
                        task_id=f"{saved.id}-delete-{n}",
                    )
            else:
                ensure_tick(services, saved.id, doc)
        except Exception:
            logger.exception(
                "eval_sweep_group_failed", extra={"json_fields": {"eval_run_id": saved.id}}
            )
    if page.next_cursor:
        epoch = int(utc_now().timestamp() // STALE_TICK_S)
        suffix = hashlib.sha256(page.next_cursor.encode()).hexdigest()[:16]
        services.queue.enqueue(
            "sweep", {"cursor": page.next_cursor}, task_id=f"eval-sweep-{epoch}-{suffix}",
        )
    return len(page.items)
