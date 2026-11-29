"""Native admission, slot limits and exactly-once group accounting in Firestore."""

import pytest
from helpers.scheduler import finish, group, provider, tick

from onolys_eval_backend import eval_scheduler as sched

pytestmark = pytest.mark.emulator


def test_successor_is_queued_before_ownership_or_cell_creation(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    observed = []
    claim = s.repository.claim_tick

    def inspect(*args):
        observed.append([(task.kind, task.payload) for task in s.queue.transport.pending])
        assert s.repository.get_run(rid).get("tick_owner") is None
        assert not s.repository.list_cells(rid)
        return claim(*args)

    monkeypatch.setattr(s.repository, "claim_tick", inspect)
    assert tick(s, rid) == "ran"
    assert observed == [[("tick", {"eval_run_id": rid, "n": 2})]]
    assert len(s.repository.list_cells(rid)) == 1


def test_each_session_runs_serially_and_usage_is_folded_once(native_services):
    s = native_services
    rid = group(s, ("miti",), sessions=2, repeats=2)
    for _ in range(2):
        tick(s, rid)
        pending = [cell for cell in s.repository.list_cells(rid) if cell.status == "pending"]
        assert len(pending) == 2 and len({cell.sid for cell in pending}) == 2
        for cell in pending:
            finish(s, cell, usage={"input_tokens": 10, "output_tokens": 2, "calls": 1, "cost_usd": .25})
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "done" and saved["done_units"] == 4
    assert saved["usage"] == {"input_tokens": 40, "output_tokens": 8, "calls": 4, "cost_usd": 1.0}
    assert saved["cost_usd_est"] == 1.0
    assert tick(s, rid) == "noop" and s.repository.get_run(rid) == saved
    assert s.repository.get_slots(provider(s, rid))["holders"] == {}


def test_duplicate_and_stale_ticks_do_not_admit_twice(native_services):
    s = native_services
    rid = group(s, ("miti",))
    assert sched.run_tick(s, rid, 1) == "ran"
    snapshot = s.repository.get_run(rid)
    assert sched.run_tick(s, rid, 1) == "noop"
    assert sched.run_tick(s, rid, 0) == "noop"
    assert s.repository.get_run(rid) == snapshot
    assert len(s.repository.list_cells(rid)) == 1


def test_failed_admission_releases_capacity(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    monkeypatch.setattr(s.repository, "admit_cell", lambda *args: False)
    tick(s, rid)
    assert not s.repository.list_cells(rid)
    assert s.repository.get_slots(provider(s, rid))["holders"] == {}


def test_terminal_router_failure_advances_without_repeating_paid_cell(native_services):
    s = native_services
    rid = group(s, ("miti",), repeats=2)
    tick(s, rid)
    cell = s.repository.list_cells(rid)[0]
    finish(s, cell, "failed", error="provider_unavailable", usage={"calls": 1})
    tick(s, rid)
    cells = s.repository.list_cells(rid)
    assert len(cells) == 2 and {cell.repeat for cell in cells} == {0, 1}
    final = next(cell for cell in cells if cell.status == "pending")
    finish(s, final)
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "partial"
    assert (saved["done_units"], saved["failed_units"]) == (1, 1)
    assert "provider_skips" not in saved and "provider_cooldowns" not in saved
