"""Cancellation stops new native cells while keeping paid inflight completions."""

from datetime import UTC, datetime, timedelta

import pytest
from helpers.app import AUTH, client
from helpers.runs import SEL2, start
from helpers.scheduler import finish, group, provider, tick

pytestmark = pytest.mark.emulator


def cancel(services, rid):
    return client(services=services).post(f"/v1/runs/{rid}/cancel", headers=AUTH)


def test_cancel_sets_timestamp_and_is_idempotent(native_services):
    s = native_services
    rid = group(s)
    tick(s, rid)
    first = cancel(s, rid)
    assert first.status_code == 200
    saved = s.repository.get_run(rid)
    assert saved["cancel_requested"] and saved["cancelled_at"]
    assert first.json() == {"run_id": rid, "status": "running", "cancelled_at": saved["cancelled_at"]}
    assert cancel(s, rid).json() == first.json()
    assert s.repository.get_run(rid) == saved


@pytest.mark.parametrize("first_outcome", ["done", "failed"])
def test_no_new_admission_while_live_worker_finishes(native_services, first_outcome):
    s = native_services
    rid = group(s, sessions=2, repeats=3)
    tick(s, rid)
    cells = s.repository.list_cells(rid)
    assert len(cells) == 2
    # Claim before cancellation, as a paid worker would.
    now = datetime.now(UTC)
    for cell in cells:
        assert s.repository.claim_cell(cell.cell_id, "paid-worker", now,
                                        now + timedelta(minutes=15)) == "claimed"
    cancel(s, rid)
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "running" and saved["cancelled_units"] == 4
    assert len(s.repository.get_slots(provider(s, rid))["holders"]) == 2
    assert client(services=s).post(f"/v1/runs/{rid}/delete", headers=AUTH,
                                   json={"confirm_run_id": rid}).status_code == 409
    for i, cell in enumerate(cells):
        outcome = first_outcome if i == 0 else "failed"
        assert s.repository.finish_cell(cell.cell_id, "paid-worker", 1, {
            "status": outcome,
            "error": None if outcome == "done" else {"code": "deadline_exceeded"},
        })
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert (saved["status"], saved["done_units"], saved["failed_units"], saved["cancelled_units"]) == (
        ("partial", 1, 1, 4) if first_outcome == "done" else ("cancelled", 0, 2, 4)
    )
    assert len(s.repository.list_cells(rid)) == 2
    assert s.repository.get_slots(provider(s, rid))["holders"] == {}


def test_cancelling_one_run_preserves_finished_work_and_its_launch_sibling(services):
    s = services
    launch = start(client(services=s), selection=SEL2, repeats=3, engines=["oneshot-single"])
    assert launch.status_code == 200, launch.text
    first, second = launch.json()["runs"]
    rid, sibling_id = first["run_id"], second["run_id"]
    sibling = s.repository.get_run(sibling_id)
    assert s.repository.get_run(rid)["launch_id"] == sibling["launch_id"]
    assert first["combo_key"] != second["combo_key"]

    tick(s, rid)
    (finished,) = s.repository.list_cells(rid)
    finish(s, finished)
    report = s.repository.get_report(finished.cell_id)
    assert report
    tick(s, rid)
    tick(s, sibling_id)
    inflight = next(cell for cell in s.repository.list_cells(rid) if cell.repeat == 1)
    now = datetime.now(UTC)
    assert s.repository.claim_cell(inflight.cell_id, "worker", now,
                                   now + timedelta(minutes=15)) == "claimed"
    (sibling_cell,) = s.repository.list_cells(sibling_id)
    assert s.repository.claim_cell(sibling_cell.cell_id, "sibling", now,
                                   now + timedelta(minutes=15)) == "claimed"
    sibling_before = s.repository.get_run(sibling_id)
    sibling_cell_before = s.repository.get_cell(sibling_cell.cell_id)
    assert sibling_before["status"] == "running"

    assert cancel(s, rid).status_code == 200
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert (saved["status"], saved["done_units"], saved["cancelled_units"]) == ("running", 1, 1)
    assert s.repository.get_report(finished.cell_id) == report
    assert s.repository.get_cell(inflight.cell_id).status == "running"
    assert s.repository.finish_cell(inflight.cell_id, "worker", 1, {"status": "done"})
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert (saved["status"], saved["done_units"], saved["cancelled_units"]) == ("partial", 2, 1)
    assert {cell.status for cell in s.repository.list_cells(rid)} == {"done"}
    assert s.repository.get_run(sibling_id) == sibling_before
    assert s.repository.get_cell(sibling_cell.cell_id) == sibling_cell_before
    assert s.repository.finish_cell(sibling_cell.cell_id, "sibling", 1, {"status": "done"})
    tick(s, sibling_id)
    assert s.repository.get_run(sibling_id)["done_units"] == 1
    assert cancel(s, sibling_id).status_code == 200
    tick(s, sibling_id)


def test_tick_cancels_pending_cell_without_worker_delivery(native_services):
    s = native_services
    rid = group(s, repeats=3)
    tick(s, rid)
    (cell,) = s.repository.list_cells(rid)
    assert (cell.status, cell.attempt) == ("pending", 0)
    assert cancel(s, rid).status_code == 200

    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert (saved["status"], saved["done_units"], saved["cancelled_units"]) == ("cancelled", 0, 3)
    assert [(cell.status, cell.attempt) for cell in s.repository.list_cells(rid)] == [("cancelled", 0)]
    assert s.repository.get_slots(provider(s, rid))["holders"] == {}


def test_cancellation_rechecks_pending_status_before_writing(native_services, monkeypatch):
    s = native_services
    rid = group(s)
    tick(s, rid)
    (pending,) = s.repository.list_cells(rid)
    now = datetime.now(UTC)
    assert s.repository.claim_cell(pending.cell_id, "worker", now,
                                   now + timedelta(minutes=15)) == "claimed"
    assert cancel(s, rid).status_code == 200
    get_cell = s.repository.get_cell

    def read_stale_cell(cell_id):
        monkeypatch.setattr(s.repository, "get_cell", get_cell)
        assert cell_id == pending.cell_id
        return pending

    monkeypatch.setattr(s.repository, "get_cell", read_stale_cell)
    tick(s, rid)
    assert s.repository.get_cell(pending.cell_id).status == "running"
    assert s.repository.get_run(rid)["status"] == "running"
    assert s.repository.finish_cell(pending.cell_id, "worker", 1, {"status": "done"})
    tick(s, rid)
    assert s.repository.get_run(rid)["status"] == "partial"


def test_cancel_before_admission_finishes_without_cells(native_services):
    s = native_services
    rid = group(s, repeats=3)
    assert cancel(s, rid).json()["status"] == "queued"
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "cancelled" and saved["cancelled_units"] == 3
    assert not s.repository.list_cells(rid)
    snapshot = saved
    tick(s, rid)
    assert s.repository.get_run(rid) == snapshot


def test_pending_delivery_after_cancel_is_cancelled_without_execution(native_services):
    s = native_services
    rid = group(s)
    tick(s, rid)
    cell = s.repository.list_cells(rid)[0]
    cancel(s, rid)
    now = datetime.now(UTC)
    assert s.repository.claim_cell(cell.cell_id, "late", now,
                                    now + timedelta(minutes=15)) == "terminal"
    assert s.repository.get_cell(cell.cell_id).status == "cancelled"
    tick(s, rid)
    assert s.repository.get_run(rid)["status"] == "cancelled"


@pytest.mark.parametrize("status", ["done", "partial", "failed", "cancelled", "deleting"])
def test_cancel_terminal_group_is_a_noop(native_services, status):
    s = native_services
    rid = group(s)
    s.repository.update_run(rid, {"status": status})
    saved = s.repository.get_run(rid)
    assert cancel(s, rid).json() == {"run_id": rid, "status": status, "cancelled_at": None}
    assert s.repository.get_run(rid) == saved


def test_unknown_cancel_is_404(native_services):
    assert cancel(native_services, "missing").status_code == 404
