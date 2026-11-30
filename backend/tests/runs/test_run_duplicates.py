"""Launch duplicate detection and session-set identity."""

from dataclasses import replace

import pytest
from helpers.app import client
from helpers.read_runs import make_run, two_session_services
from helpers.runs import SEL1, SEL2, queued, saved_upload, start

from onolys_eval_backend.runs import create


def test_launch_collects_all_matches_before_writing_any_runs(services):
    c = client(services=services)
    repo = services.repository
    rid, _ = make_run(c, selection={**SEL1, "efforts": ["high"]})
    another, _ = make_run(c, selection={**SEL1, "efforts": ["high"]}, allow_duplicates=True)
    repo.update_run(rid, {"status": "done"})
    repo.update_run(another, {"status": "running"})
    before = repo.list_runs()
    queue_before = list(queued(services))

    response = start(c, selection=SEL2, allow_duplicates=False)
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "duplicate_runs"
    assert {match["run_id"]: match for match in error["matches"]} == {
        run_id: {"run_id": run_id, **{
            field: doc[field] for field in
            ("combo_key", "engine", "status", "created_at", "engine_version")
        }}
        for run_id, doc in before.items()
    }
    assert repo.list_runs() == before and queued(services) == queue_before

    allowed = start(c, selection=SEL2, allow_duplicates=True)
    assert allowed.status_code == 200, allowed.text
    assert len(allowed.json()["runs"]) == 2
    assert len(repo.list_runs()) == 4 and len(queued(services)) == 4


@pytest.mark.parametrize(("status", "expected"), [
    ("queued", 409), ("running", 409), ("done", 409),
    ("partial", 200), ("cancelled", 200), ("failed", 200), ("deleting", 200),
])
def test_duplicate_check_filters_run_status(services, status, expected):
    c = client(services=services)
    rid, _ = make_run(c)
    services.repository.update_run(rid, {"status": status})
    response = start(c, name="different label")
    assert response.status_code == expected, response.text


@pytest.mark.parametrize(("field", "value"), [
    ("language", "fr"),
    ("change_goal", "different goal"),
    ("coded_span", {"start_turn": 0, "end_turn": 1}),
])
def test_upload_overrides_change_dedupe_key_and_keep_session_set(services, field, value):
    saved_upload(services, has_gold=True)
    c = client(services=services)
    base = {"input": {"upload_id": "saved"}}
    a, a_sids = make_run(c, **base)
    b, b_sids = make_run(c, **base, **{field: value})
    assert a_sids != b_sids
    old, new = (services.repository.get_run(rid) for rid in (a, b))
    assert new["session_set_hash"] == old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]


def test_dataset_language_override_keeps_item_set(services):
    c = client(services=services)
    a, a_sids = make_run(c, language="en")
    b, b_sids = make_run(c, language="fr")
    assert a_sids != b_sids
    old, new = (services.repository.get_run(rid) for rid in (a, b))
    assert new["session_set_hash"] == old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]


def test_session_set_ignores_order_and_distinguishes_dataset_items(services):
    two_session_services(services)
    first = services.datasets.read_json("datasets/synthetic/one/transcript.json")
    services.datasets.write_json("datasets/synthetic/two/transcript.json", first)
    services.datasets.delete("datasets/synthetic/one/gold.json")
    c = client(services=services)

    def selection(ids):
        return {"dataset_id": "synthetic", "session_ids": ids}

    a, _ = make_run(c, input=selection(["one", "two"]))
    response = start(c, input=selection(["two", "one"]))
    assert response.status_code == 409, response.text
    assert response.json()["error"]["matches"][0]["run_id"] == a

    b, _ = make_run(c, input=selection(["two", "one"]), allow_duplicates=True)
    x, _ = make_run(c, input=selection(["one"]))
    y, _ = make_run(c, input=selection(["two"]))
    docs = [services.repository.get_run(rid) for rid in (a, b, x, y)]
    assert docs[0]["session_set_hash"] == docs[1]["session_set_hash"]
    assert len({doc["session_set_hash"] for doc in (docs[0], docs[2], docs[3])}) == 3


@pytest.mark.parametrize("change", ["transcript", "gold"])
def test_different_content_changes_item_identity(services, change):
    c = client(services=services)
    rid, _ = make_run(c)
    if change == "gold":
        services.datasets.delete("datasets/synthetic/one/gold.json")
    else:
        path = "datasets/synthetic/one/transcript.json"
        changed = services.datasets.read_json(path)
        changed["turns"][0]["text"] += " More context."
        services.datasets.write_json(path, changed)

    new_id, _ = make_run(c)
    old, new = (services.repository.get_run(run_id) for run_id in (rid, new_id))
    assert new["session_set_hash"] != old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]


@pytest.mark.parametrize("change", ["model", "effort", "repeats", "engine", "version", "route"])
def test_dedupe_key_tracks_execution_settings(services, monkeypatch, change):
    c = client(services=services)
    rid, _ = make_run(c)
    overrides = {}
    if change == "model":
        overrides["selection"] = {
            "models": ["openai"], "tiers": ["gpt-6.1-terra"], "efforts": ["low"],
        }
    elif change == "effort":
        overrides["selection"] = {**SEL1, "efforts": ["high"]}
    elif change == "repeats":
        overrides["repeats"] = 3
    elif change == "engine":
        overrides["engines"] = ["oneshot-single"]
    elif change == "version":
        old_identity = create.engine_identity()
        monkeypatch.setattr(create, "engine_identity", lambda: {
            **old_identity, "engine_version": old_identity["engine_version"] + 1,
        })
    else:
        raw = services.routes.raw_routes
        services.routes = replace(services.routes, raw_routes={
            **raw, "mid": {**raw["mid"], "max_retries": 4},
        })

    new_id, _ = make_run(c, **overrides)
    old, new = (services.repository.get_run(run_id) for run_id in (rid, new_id))
    assert new["session_set_hash"] == old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]
    if change == "route":
        assert new["combo_key"] == old["combo_key"]
        assert new["route_snapshot"] != old["route_snapshot"]
