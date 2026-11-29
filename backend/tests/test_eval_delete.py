"""Ordered native deletion is resumable and preserves immutable shared input blobs."""

import hashlib
import hmac

import pytest
from helpers.app import AUTH, client
from helpers.scheduler import finish, group, provider, tick

from onolys_eval_backend.eval_delete import run_delete

pytestmark = pytest.mark.emulator


def finished(services):
    rid = group(services, ("miti",), sessions=2)
    tick(services, rid)
    for cell in services.repository.list_cells(rid):
        finish(services, cell, report={"synthetic": True})
        services.blobs.put_bytes(f"eval-reports/{cell.cell_id}/trace.json", b"{}", "application/json")
    tick(services, rid)
    assert services.repository.get_run(rid)["status"] == "done"
    return rid


def delete(services, rid, confirm=None, **kwargs):
    return client(services=services, **kwargs).post(
        f"/v1/runs/{rid}/delete", headers=AUTH,
        json={"confirm_run_id": rid if confirm is None else confirm})


def test_delete_rejects_active_mismatched_unknown_and_unallowlisted(native_services):
    s = native_services
    active = group(s, ("miti",))
    assert delete(s, active).status_code == 409
    rid = finished(s)
    for confirm in ("", "other"):
        assert delete(s, rid, confirm).status_code == 422
    assert delete(s, "missing").status_code == 404
    assert delete(s, rid, claims={"email": "outsider@example.com", "email_verified": True}).status_code == 403
    assert s.repository.get_run(rid)["status"] == "done"


def test_accepted_delete_is_queued_and_logged_without_email(native_services, caplog):
    import logging
    s = native_services
    rid = finished(s)
    with caplog.at_level(logging.INFO):
        response = delete(s, rid)
    assert response.status_code == 202 and response.json() == {"run_id": rid, "status": "deleting"}
    task = s.queue.transport.pending[-1]
    assert (task.kind, task.payload, task.task_id) == (
        "delete", {"eval_run_id": rid, "n": 1}, f"{rid}-delete-1")
    row = next(row for row in client(services=s).get("/v1/runs", headers=AUTH).json()["runs"]
               if row["run_id"] == rid)
    assert row["status"] == "deleting" and tick(s, rid) == "noop"
    log = next(record for record in caplog.records if record.message == "eval_run_delete_requested")
    expected = hmac.new(s.config.uid_hmac_key.get_secret_value().encode(), b"alice@example.com",
                        hashlib.sha256).hexdigest()[:16]
    assert log.json_fields["email_hash"] == expected and "alice@example.com" not in caplog.text


def test_delete_removes_only_its_cells_and_outputs_preserving_inputs(native_services):
    s = native_services
    rid, other = finished(s), finished(s)
    cells = s.repository.list_cells(rid)
    sessions = [s.repository.get_session(cell.sid) for cell in cells]
    assert delete(s, rid).status_code == 202
    assert run_delete(s, rid, 1) == "deleted"
    assert run_delete(s, rid, 1) == "noop"
    assert s.repository.get_run(rid) is None
    for cell, session in zip(cells, sessions, strict=True):
        assert s.repository.get_cell(cell.cell_id) is None
        assert not s.blobs.exists(f"eval-reports/{cell.cell_id}/trace.json")
        assert s.repository.get_session(cell.sid) == session
        assert s.blobs.exists(session.transcript_ref.path)
    assert len(s.repository.list_cells(other)) == 2
    assert s.repository.get_run(other)["status"] == "done"
    assert s.repository.get_slots(provider(s, other))["holders"] == {}


def test_midway_failure_keeps_group_for_retry_and_group_is_deleted_last(native_services, monkeypatch):
    s = native_services
    rid = finished(s)
    delete(s, rid)
    remove = s.repository.delete_cell
    calls = [0]

    def crash(cell_id):
        assert s.repository.get_run(rid) is not None
        calls[0] += 1
        if calls[0] == 2:
            raise ConnectionError("Synthetic blob failure")
        remove(cell_id)

    monkeypatch.setattr(s.repository, "delete_cell", crash)
    assert run_delete(s, rid, 1) == "failed"
    assert len(s.repository.list_cells(rid)) == 1
    saved = s.repository.get_run(rid)
    assert saved["status"] == "deleting" and saved["delete_n"] == 1
    assert s.queue.transport.pending[-1].task_id == f"{rid}-delete-2"
    monkeypatch.setattr(s.repository, "delete_cell", remove)
    assert run_delete(s, rid, 2) == "deleted"
    assert not s.repository.list_cells(rid)


def test_authenticated_task_route_dispatches_native_delete(native_services):
    s = native_services
    rid = finished(s)
    delete(s, rid)
    c = client(services=s)
    assert c.post("/tasks/delete", json={"eval_run_id": rid, "n": 1}).status_code == 401
    assert c.post("/tasks/delete", headers=AUTH,
                  json={"eval_run_id": rid, "n": 1}).status_code == 200
    assert s.repository.get_run(rid) is None
