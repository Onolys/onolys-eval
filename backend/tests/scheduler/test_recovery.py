"""Durable recovery survives consumed Cloud Tasks names and uncertain cell reads."""

from datetime import UTC, datetime, timedelta

import pytest
from helpers.scheduler import group, provider, tick

from onolys_eval_backend.scheduler import recovery
from onolys_eval_backend.scheduler.tasks import dispatch_tick
from onolys_eval_backend.scheduler.tick import run_tick

pytestmark = pytest.mark.emulator


def test_busy_delivery_queues_recovery_beyond_the_current_lease(native_services):
    s = native_services
    rid = group(s, ("miti",))
    now = datetime.now(UTC)
    assert s.repository.claim_tick(rid, 1, now.isoformat(), "slow-owner",
                                    (now + timedelta(minutes=2)).isoformat()) == "claimed"
    assert run_tick(s, rid, 2) == "busy"
    task = s.queue.transport.pending[-1]
    assert task.kind == "tick" and task.payload["recover"] is True
    assert task.payload["resume_key"] == "slow-owner"
    assert task.task_id == f"{rid}-tick-recover-slow-owner"
    assert not s.repository.list_cells(rid)


def test_recovery_resolves_latest_sequence_and_uses_a_distinct_successor(native_services):
    s = native_services
    rid = group(s, ("miti",))
    tick(s, rid)
    assert dispatch_tick(s, {"eval_run_id": rid, "n": 1,
                                   "recover": True, "resume_key": "crash"}) == {"status": "ok"}
    assert any(task.task_id == f"{rid}-tick-3-resume-crash" for task in s.queue.transport.pending)
    assert len(s.repository.list_cells(rid)) == 1


def test_uncertain_active_lookup_keeps_slot_and_does_not_repeat_paid_admission(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    tick(s, rid)
    cell = s.repository.list_cells(rid)[0]
    get = s.repository.get_cell

    def uncertain(cell_id):
        if cell_id == cell.cell_id:
            raise ConnectionError("Synthetic storage interruption")
        return get(cell_id)

    monkeypatch.setattr(s.repository, "get_cell", uncertain)
    for _ in range(4):
        tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["sessions"][cell.sid]["active_run_id"] == cell.cell_id
    assert saved["failed_units"] == 0
    assert cell.cell_id in s.repository.get_slots(provider(s, rid))["holders"]
    assert len(s.repository.list_cells(rid)) == 1


def test_stalled_pending_cell_requeues_in_new_epoch(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    tick(s, rid)
    cell = s.repository.list_cells(rid)[0]
    stamp = cell.created_at + timedelta(minutes=2)
    monkeypatch.setattr(recovery, "utc_now", lambda: stamp)
    recovery.recover_cell(s, cell)
    first = s.queue.transport.pending[-1].task_id
    recovery.recover_cell(s, cell)
    assert sum(task.task_id == first for task in s.queue.transport.pending) == 1
    monkeypatch.setattr(recovery, "utc_now", lambda: stamp + timedelta(minutes=2))
    recovery.recover_cell(s, cell)
    assert s.queue.transport.pending[-1].task_id != first
    assert s.queue.transport.pending[-1].payload == {"cell_id": cell.cell_id}


def test_created_cell_keeps_capacity_when_initial_delivery_enqueue_fails(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    enqueue = s.queue.enqueue

    def fail_cell(kind, *args, **kwargs):
        if kind == "cell":
            raise ConnectionError("Synthetic queue interruption")
        return enqueue(kind, *args, **kwargs)

    monkeypatch.setattr(s.queue, "enqueue", fail_cell)
    tick(s, rid)
    cell = s.repository.list_cells(rid)[0]
    assert cell.cell_id in s.repository.get_slots(provider(s, rid))["holders"]
    monkeypatch.setattr(s.queue, "enqueue", enqueue)
    tick(s, rid)
    assert s.repository.get_run(rid)["sessions"][cell.sid]["active_run_id"] == cell.cell_id
    assert len(s.repository.list_cells(rid)) == 1


def test_watchdog_recovery_uses_fresh_successor_identity(native_services):
    s = native_services
    rid = group(s, ("miti",))
    tick(s, rid)
    stale = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    s.repository.update_run(rid, {"last_tick_at": stale})
    assert recovery.ensure_tick(s, rid, s.repository.get_run(rid))
    task = s.queue.transport.pending[-1]
    assert task.payload["recover"] is True
    assert task.payload["resume_key"].startswith("watchdog-")
    dispatch_tick(s, task.payload)
    assert s.queue.transport.pending[-1].task_id.endswith("-resume-" + task.payload["resume_key"])


def test_scheduler_sweep_accepts_no_request_body(native_services):
    from helpers.app import AUTH, client

    c = client(services=native_services)
    assert c.post("/tasks/sweep").status_code == 401
    response = c.post("/tasks/sweep", headers=AUTH)
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "scanned": 0}
