"""Firestore lease fencing protects overlapping ticks and cancellation races."""

from datetime import UTC, datetime, timedelta

import pytest
from helpers.scheduler import finish, group, tick

from onolys_eval_backend.scheduler import admission
from onolys_eval_backend.scheduler import tick as tick_module
from onolys_eval_backend.scheduler.plan import plan_cells, run_id_for
from onolys_eval_backend.scheduler.tick import run_tick

pytestmark = pytest.mark.emulator


def test_slow_tick_excludes_next_delivery_without_losing_created_refs(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",), sessions=2)
    create = admission._create
    overlaps = []

    def slow(*args):
        overlaps.append(run_tick(s, rid, 2))
        return create(*args)

    monkeypatch.setattr(admission, "_create", slow)
    tick(s, rid)
    assert overlaps == ["busy", "busy"]
    saved = s.repository.get_run(rid)
    assert sum(bool(entry["active_run_id"]) for entry in saved["sessions"].values()) == 2
    for cell in s.repository.list_cells(rid):
        finish(s, cell)
    tick(s, rid)
    assert s.repository.get_run(rid)["done_units"] == 2


def test_cancel_between_idle_sessions_prevents_later_start(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",), sessions=2)
    create = admission._create

    def cancel_after_first(*args):
        result = create(*args)
        s.repository.cancel_run(rid)
        return result

    monkeypatch.setattr(admission, "_create", cancel_after_first)
    tick(s, rid)
    assert len(s.repository.list_cells(rid)) == 1
    assert s.repository.get_run(rid)["cancelled_units"] == 1


def test_cancellation_inside_atomic_admission_prevents_creation(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    admit = s.repository.admit_cell

    def cancel_then_admit(*args):
        s.repository.cancel_run(rid)
        return admit(*args)

    monkeypatch.setattr(s.repository, "admit_cell", cancel_then_admit)
    tick(s, rid)
    assert not s.repository.list_cells(rid)
    assert s.repository.get_run(rid)["status"] == "cancelled"


def test_expired_owner_cannot_save_release_or_admit(native_services):
    s = native_services
    rid = group(s, ("miti",))
    now = datetime.now(UTC)
    old = now - timedelta(minutes=10)
    assert s.repository.claim_tick(rid, 1, old.isoformat(), "old",
                                    (old + timedelta(seconds=1)).isoformat()) == "claimed"
    assert s.repository.claim_tick(rid, 2, now.isoformat(), "new",
                                    (now + timedelta(minutes=1)).isoformat()) == "claimed"
    assert not s.repository.save_tick(rid, "old", {"status": "failed"})
    s.repository.release_tick(rid, "old")
    assert s.repository.get_run(rid)["tick_owner"] == "new"


def test_creation_before_group_save_is_adopted_without_new_cell(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    save = tick_module._save
    count = [0]

    def crash_after_admission(*args):
        count[0] += 1
        if count[0] == 2:
            raise RuntimeError("Synthetic process interruption")
        return save(*args)

    monkeypatch.setattr(tick_module, "_save", crash_after_admission)
    with pytest.raises(RuntimeError):
        tick(s, rid)
    assert len(s.repository.list_cells(rid)) == 1
    saved = s.repository.get_run(rid)
    sid, entry = next(iter(saved["sessions"].items()))
    assert entry["active_run_id"] is None
    expected = run_id_for(rid, sid, plan_cells(saved)[0], 0)
    assert s.repository.get_cell(expected) is not None
    monkeypatch.setattr(tick_module, "_save", save)
    tick(s, rid)
    assert len(s.repository.list_cells(rid)) == 1
    assert s.repository.get_run(rid)["sessions"][sid]["active_run_id"] == expected


def test_successor_enqueue_failure_does_not_advance_or_claim(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    before = s.repository.get_run(rid)

    def fail(*args, **kwargs):
        raise PermissionError("Synthetic queue failure")

    monkeypatch.setattr(s.queue, "enqueue", fail)
    with pytest.raises(PermissionError):
        tick(s, rid)
    assert s.repository.get_run(rid) == before
    assert not s.repository.list_cells(rid)
