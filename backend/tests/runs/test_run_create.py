"""Eval run launch and pinned rerun behavior."""

import json
from copy import deepcopy

import pytest
from helpers.app import AUTH, client
from helpers.runs import SEL1, SEL2, SELECTION_JEV, queued, start
from onolys_engine import MAX_CHANGE_GOAL_CHARS

from onolys_eval_backend.constants import CELL_MAX_ATTEMPTS, MAX_UNITS
from onolys_eval_backend.eval_group import build_run_doc, session_entry
from onolys_eval_backend.storage import write_json


def rerun(c, rid, **changes):
    return c.post(
        f"/v1/runs/{rid}/rerun", headers=AUTH,
        json=changes,
    )


def sessions_of(services):
    return list(services.repository.sessions.stream())


def test_launch_queues_one_tick_per_run_and_starts_without_cells(services):
    c = client(services=services)
    response = start(c, selection=SEL2, repeats=3)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"launch_id", "runs"}
    assert len(body["runs"]) == 2
    run_ids = []
    for row in body["runs"]:
        rid = row["run_id"]
        run_ids.append(rid)
        doc = services.repository.get_run(rid)
        assert row == {
            "run_id": rid, "status": "queued", "engine": "miti", "combo_key": doc["combo_key"],
        }
        assert (doc["tick_seq"], doc["cancel_requested"]) == (1, False)
        assert doc["cells_wait"] == {}
        ((sid, entry),) = doc["sessions"].items()
        assert len(sid) == 32 and entry["dataset_session_id"] == "one" and entry["runs"] == []
        assert (entry["order"], entry["cursor"], entry["active_run_id"]) == (0, 0, None)
        assert services.repository.list_cells(rid) == []
    assert queued(services) == [
        {"kind": "tick", "payload": {"eval_run_id": rid, "n": 1}, "delay_seconds": 0}
        for rid in run_ids
    ]


def test_launch_preserves_saved_session_order(services):
    c = client(services=services)
    write_json(services.datasets, "datasets/synthetic/manifest.json", _two_sessions(services))
    response = start(c, input={"dataset_id": "synthetic", "session_ids": ["two", "one"]})
    assert response.status_code == 200, response.text
    rid = response.json()["runs"][0]["run_id"]
    doc = services.repository.get_run(rid)
    # Firestore does not preserve map key order.
    ordered = sorted(doc["sessions"].values(), key=lambda s: s["order"])
    assert [s["dataset_session_id"] for s in ordered] == ["two", "one"]
    assert [s["order"] for s in ordered] == [0, 1]


def _two_sessions(services):
    from helpers.native import manifest
    from helpers.uploads import transcript

    m = manifest()
    m["sessions"][0]["coded_span"]["end_turn"] = 2
    m["sessions"].append({**m["sessions"][0], "session_id": "two", "title": "Two"})
    write_json(services.datasets, "datasets/synthetic/two/transcript.json", transcript())
    return m


def test_enqueue_failure_marks_the_run_failed(services):
    def boom(*a, **k):
        raise RuntimeError("queue down")

    services.queue.enqueue = boom
    c = client(services=services)
    r = start(c)
    assert r.status_code == 200 and r.json()["runs"][0]["status"] == "failed"


def test_same_inputs_reuse_one_session_across_runs(services):
    c = client(services=services)
    a = start(c).json()["runs"][0]["run_id"]
    b = start(c, allow_duplicates=True).json()["runs"][0]["run_id"]
    assert list(services.repository.get_run(a)["sessions"]) == list(
        services.repository.get_run(b)["sessions"])
    assert len(sessions_of(services)) == 1


def test_rerun_reuses_pinned_sid_and_keeps_response_shape(services):
    c = client(services=services)
    rid = start(c, name="Orig").json()["runs"][0]["run_id"]
    old = services.repository.get_run(rid)
    before = len(sessions_of(services))
    r = rerun(c, rid)
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"run_id", "status", "engine", "combo_key", "launch_id"}
    new = services.repository.get_run(r.json()["run_id"])
    assert new["name"] == old["name"]
    assert list(new["sessions"]) == list(old["sessions"]) and len(sessions_of(services)) == before
    assert new["route_snapshot"] == old["route_snapshot"] and new["input"] == old["input"]
    assert new["model_kind"] == old["model_kind"] == "chat"
    assert new["session_set_hash"] == old["session_set_hash"]
    assert new["dedupe_key"] == old["dedupe_key"]
    assert new["launch_id"] == r.json()["launch_id"] != old["launch_id"]
    assert r.json()["run_id"] != rid and services.repository.get_run(rid) == old
    assert len(services.repository.list_runs()) == 2
    assert queued(services)[-1]["payload"]["eval_run_id"] == r.json()["run_id"]


def test_classifier_launch_and_rerun_queue_the_typesafe_route(services):
    c = client(services=services)
    response = start(c, engines=["miti-jev"], selection=SELECTION_JEV)
    assert response.status_code == 200, response.text
    (launch,) = response.json()["runs"]
    assert launch["engine"] == "miti-jev" and launch["status"] == "queued"
    saved = services.repository.get_run(launch["run_id"])
    assert saved["combo_key"] == "typesafe/jev-1.14.0/none"
    route = saved["route_snapshot"]["route"]
    assert route["litellm_id"] == "typesafe/jev-1.14.0"
    assert "reasoning_effort" not in route["extra_params"]

    response = rerun(c, launch["run_id"])
    assert response.status_code == 200, response.text
    repeated = services.repository.get_run(response.json()["run_id"])
    assert repeated["route_snapshot"] == saved["route_snapshot"]
    assert repeated["model_kind"] == saved["model_kind"] == "classifier"
    assert list(repeated["sessions"]) == list(saved["sessions"])
    assert len(queued(services)) == 2


@pytest.mark.parametrize(
    "engine, selection, saved_kind, model",
    [
        ("miti", SEL1, "classifier", "claude"),
        ("miti-jev", SELECTION_JEV, "chat", "typesafe"),
    ],
)
def test_rerun_rejects_saved_model_kind_mismatch(
    services, engine, selection, saved_kind, model,
):
    c = client(services=services)
    response = start(c, engines=[engine], selection=selection)
    assert response.status_code == 200, response.text
    rid = response.json()["runs"][0]["run_id"]
    services.repository.update_run(rid, {"model_kind": saved_kind})
    before = services.repository.list_runs()
    response = rerun(c, rid)
    assert response.status_code == 422, response.text
    assert response.json()["error"] == {
        "code": "model_kind_mismatch",
        "message": f"Evaluation {engine!r} cannot use model {model!r}.",
        "engine": engine,
        "model": model,
    }
    assert services.repository.list_runs() == before
    assert len(sessions_of(services)) == 1 and len(queued(services)) == 1


def test_rerun_refused_when_pinned_session_missing_or_transcript_changed(services):
    c = client(services=services)
    rid = start(c).json()["runs"][0]["run_id"]
    saved = services.repository.get_run(rid)
    (sid, entry), = saved["sessions"].items()
    snapshot = (len(queued(services)), len(services.repository.list_runs()))

    services.repository.update_run(rid, {"sessions": {"f" * 32: entry}})
    r = rerun(c, rid)
    assert r.status_code == 409 and "no longer" in r.json()["detail"].lower()

    changed = deepcopy(entry)
    changed["transcript_sha256"] = "0" * 64
    services.repository.update_run(rid, {"sessions": {sid: changed}})
    r = rerun(c, rid)
    assert r.status_code == 409 and "changed" in r.json()["detail"].lower()
    assert snapshot == (len(queued(services)), len(services.repository.list_runs()))


def test_rerun_refused_when_pinned_transcript_blob_is_gone(services):
    c = client(services=services)
    rid = start(c).json()["runs"][0]["run_id"]
    (sid,) = services.repository.get_run(rid)["sessions"]
    assert services.blobs.delete(services.repository.get_session(sid).transcript_ref.path)
    snapshot = (len(queued(services)), len(services.repository.list_runs()))
    r = rerun(c, rid)
    assert r.status_code == 409 and "no longer" in r.json()["detail"].lower()
    assert snapshot == (len(queued(services)), len(services.repository.list_runs()))


def test_rerun_uses_frozen_resolved_route_instead_of_current_deployment(services):
    c = client(services=services)
    rid = start(c).json()["runs"][0]["run_id"]
    saved = services.repository.get_run(rid)["route_snapshot"]
    services.models.clear()
    c.app.state.config = c.app.state.config.model_copy(update={"default_preset": "removed"})
    before = len(services.repository.list_runs())
    r = rerun(c, rid)
    assert r.status_code == 200, r.text
    rerun_doc = services.repository.get_run(r.json()["run_id"])
    assert rerun_doc["route_snapshot"] == saved
    assert len(services.repository.list_runs()) == before + 1


def test_run_snapshot_comes_from_the_public_versioned_route_selection(services):
    from onolys_eval_backend.scheduler.routes import route_snapshot

    c = client(services=services)
    rid = start(c).json()["runs"][0]["run_id"]
    saved = services.repository.get_run(rid)["route_snapshot"]
    snapshot = route_snapshot(services, "configured-prod", {
        "model": "claude", "tier": "claude-sonnet-5-5", "effort": "low",
    })
    assert saved == snapshot.model_dump(mode="json")


def test_worst_case_group_doc_is_under_one_mib():
    """499 units with bounded attempt references and per-cell wait state must fit in 1 MiB."""
    sessions = {}
    per_session = 3
    for i in range(MAX_UNITS // per_session + 1):
        entry = session_entry(f"dataset-session-{i:03d}", i, "f" * 64)
        sessions[f"{i:032x}"] = entry
    cells = 0
    for entry in sessions.values():
        for j in range(per_session):
            if cells == MAX_UNITS:
                break
            cells += 1
            combo = f"claude/claude-sonnet-5-5/high-{j}"
            entry["runs"] += [
                {"run_id": f"{cells:016x}{a:016x}", "combo_key": combo, "repeat": j % 3,
                 "attempt": a, "status": "failed"}
                for a in range(CELL_MAX_ATTEMPTS)
            ]
    doc = build_run_doc(
        name="n" * 200, description="d" * 4000, input={"dataset_id": "d", "session_ids": ["s"]},
        created_by="a@example.com", created_at="2026-11-25T00:00:00+00:00", launch_id="L",
        engine="miti", combo={"model": "claude", "tier": "t", "effort": "low"},
        combo_key="claude/t/low", model_kind="chat", route_snapshot={"litellm_id": "x" * 40},
        repeats=3,
        eval_git_sha="a" * 40, protocol_version="1", engine_version=1, engine_git_sha="a" * 40,
        change_goal="g" * MAX_CHANGE_GOAL_CHARS, language="en", coded_span=None, sessions=sessions,
        total_units=MAX_UNITS,
    )
    doc["cells_wait"] = {
        f"{sid}/{j}": {"next_try_at": 1.7e9}
        for sid in sessions for j in range(per_session)
    }
    assert sum(len(e["runs"]) for e in sessions.values()) == MAX_UNITS * CELL_MAX_ATTEMPTS
    size = len(json.dumps(doc, ensure_ascii=False).encode())
    assert size < 1024 * 1024, size


def test_rerun_does_not_read_dataset_sources_again(services):
    c = client(services=services)
    rid = start(c).json()["runs"][0]["run_id"]
    # The pinned prod session is immutable: the dataset may be edited or removed afterwards.
    for path in list(services.datasets.list_keys("datasets/")):
        services.datasets.delete(path)
    r = rerun(c, rid)
    assert r.status_code == 200, r.text
    assert len(sessions_of(services)) == 1


def test_rerun_of_a_run_without_pinned_sessions_is_refused(services):
    c = client(services=services)
    rid = start(c).json()["runs"][0]["run_id"]
    services.repository.update_run(rid, {"sessions": {}})
    assert rerun(c, rid).status_code == 409


def test_rerun_refuses_changed_transcript_blob_with_original_reference(services):
    c = client(services=services)
    rid = start(c).json()["runs"][0]["run_id"]
    (sid,) = services.repository.get_run(rid)["sessions"]
    path = services.repository.get_session(sid).transcript_ref.path
    original = json.loads(services.blobs.get_bytes(path))
    original["turns"][0]["text"] += " Unexpected change."
    services.blobs.put_bytes(path, json.dumps(original).encode(), "application/json")

    assert rerun(c, rid).status_code == 409
    assert len(services.repository.list_runs()) == 1 and len(queued(services)) == 1
