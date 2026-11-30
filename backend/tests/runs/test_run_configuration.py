"""Public saved configuration and the limited rerun request."""

import pytest
from helpers.app import AUTH, client
from helpers.read_runs import detail, make_run
from helpers.runs import queued, start

from onolys_eval_backend.runs import create


def test_public_summary_and_detail_keep_singular_run_settings(services):
    c = client(services=services)
    rid, _ = make_run(c, name="French pilot", description="First session", language="fr")
    saved = services.repository.get_run(rid)
    before = (len(queued(services)), len(services.repository.list_runs()))
    summary = c.get("/v1/runs", headers=AUTH).json()["runs"][0]
    for public in (summary, detail(c, rid)):
        for key in (
            "name", "description", "input", "engine", "combo", "repeats",
            "change_goal", "language", "coded_span", "session_set_hash",
        ):
            assert public[key] == saved[key]
        assert public["session_set_hash"]
        assert "route_snapshot" not in public and "created_by" not in public
    assert "units" not in summary and "output" not in summary
    assert before == (len(queued(services)), len(services.repository.list_runs()))


@pytest.mark.parametrize("edit", [
    {"name": "x" * 201},
    {"description": "different"},
    {"engines": ["miti"]},
    {"selection": {}},
    {"repeats": 3},
])
def test_rerun_rejects_unsupported_edits_or_invalid_name(services, edit):
    c = client(services=services)
    rid, _ = make_run(c)
    response = c.post(f"/v1/runs/{rid}/rerun", headers=AUTH, json=edit)
    assert response.status_code == 422, response.text
    assert len(services.repository.list_runs()) == 1 and len(queued(services)) == 1


@pytest.mark.parametrize("edit", [{"name": "Edited"}, {"name": None}, None])
def test_rerun_uses_current_engine_and_preserves_existing_settings(services, monkeypatch, edit):
    c = client(services=services)
    rid, _ = make_run(c, name="Original", description="Original description")
    old = services.repository.get_run(rid)
    current = {"engine_version": old["engine_version"] + 1, "engine_git_sha": "b" * 40}
    monkeypatch.setattr(create, "engine_identity", lambda: current)

    response = c.post(f"/v1/runs/{rid}/rerun", headers=AUTH, json=edit)
    assert response.status_code == 200, response.text
    row = response.json()
    new = services.repository.get_run(row["run_id"])
    assert new["name"] == (old["name"] if edit is None else edit["name"])
    for key in ("description", "input", "change_goal", "language", "coded_span", "repeats",
                "route_snapshot", "combo", "engine", "session_set_hash"):
        assert new[key] == old[key]
    assert new["engine_version"] == current["engine_version"] and isinstance(new["engine_version"], int)
    assert new["engine_git_sha"] == current["engine_git_sha"]
    assert new["dedupe_key"] != old["dedupe_key"]
    assert row["engine"] == new["engine"] and row["combo_key"] == new["combo_key"]
    assert row["status"] == "queued" and row["launch_id"] == new["launch_id"]


def test_rerun_rejects_a_malformed_versioned_snapshot(services):
    c = client(services=services)
    rid, _ = make_run(c)
    saved = services.repository.get_run(rid)["route_snapshot"]
    saved["version"] = 999
    services.repository.update_run(rid, {"route_snapshot": saved})
    response = c.post(f"/v1/runs/{rid}/rerun", headers=AUTH)
    assert response.status_code == 422, response.text
    assert len(services.repository.list_runs()) == 1


@pytest.mark.parametrize(("field", "limit"), [("name", 200), ("description", 4000)])
def test_launch_metadata_bounds(services, field, limit):
    c = client(services=services)
    assert start(c, **{field: "x" * limit}).status_code == 200
    assert start(c, **{field: "x" * (limit + 1)}).status_code == 422
    assert len(services.repository.list_runs()) == 1
