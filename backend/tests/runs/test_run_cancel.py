"""Cancellation stops new native cells while keeping paid inflight completions."""

import pytest
from helpers.app import AUTH, client
from helpers.scheduler import group, provider, tick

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


def test_no_new_admission_while_live_worker_finishes(native_services):
    s = native_services
    rid = group(s, ("miti",), sessions=2, repeats=3)
    tick(s, rid)
    cells = s.repository.list_cells(rid)
    assert len(cells) == 2
    # Claim before cancellation, as a paid worker would.
    from datetime import UTC, datetime, timedelta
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
        assert s.repository.finish_cell(cell.cell_id, "paid-worker", 1, {
            "status": "done" if i == 0 else "failed",
            "error": None if i == 0 else {"code": "deadline_exceeded"},
        })
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert (saved["status"], saved["done_units"], saved["failed_units"], saved["cancelled_units"]) == (
        "partial", 1, 1, 4)
    assert len(s.repository.list_cells(rid)) == 2
    assert s.repository.get_slots(provider(s, rid))["holders"] == {}


def test_cancel_before_admission_finishes_without_cells(native_services):
    s = native_services
    rid = group(s, repeats=2)
    assert cancel(s, rid).json()["status"] == "queued"
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "cancelled" and saved["cancelled_units"] == 6
    assert not s.repository.list_cells(rid)
    snapshot = saved
    tick(s, rid)
    assert s.repository.get_run(rid) == snapshot


def test_pending_delivery_after_cancel_is_cancelled_without_execution(native_services):
    from datetime import UTC, datetime, timedelta
    s = native_services
    rid = group(s, ("miti",))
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
    rid = group(s, ("miti",))
    s.repository.update_run(rid, {"status": status})
    saved = s.repository.get_run(rid)
    assert cancel(s, rid).json() == {"run_id": rid, "status": status, "cancelled_at": None}
    assert s.repository.get_run(rid) == saved


def test_unknown_cancel_is_404(native_services):
    assert cancel(native_services, "missing").status_code == 404
