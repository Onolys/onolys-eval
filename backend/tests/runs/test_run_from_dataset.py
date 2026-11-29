"""Run creation from dataset sessions: expansion, defaults and gold handling."""

from helpers.app import client
from helpers.runs import SEL2, queued, start
from helpers.uploads import gold, transcript


def test_expansion_human_once_and_immutable_provenance(services):
    c = client(services=services)
    response = start(
        c,
        engines=["human", "miti", "oneshot-single"],
        selection=SEL2,
        repeats=3,
    )
    assert response.status_code == 200, response.text
    rid = response.json()["run_id"]
    run = services.repository.get_run(rid)
    # 1 Human + 2 AI engines x 2 combos x 3 repeats = 13 planned; Human is done at creation.
    assert run["total_units"] == 13 and run["completed_units"] == 1
    assert [t["kind"] for t in queued(services)] == ["tick"]
    assert run["created_by"] == "alice@example.com"
    assert run["engine_versions"]["oneshot-single"] and run["engine_git_sha"]
    assert set(run["saved_config"]["resolved_combos"]) == {
        "claude/claude-sonnet-5-5/low",
        "claude/claude-sonnet-5-5/high",
    }
    ((sid, entry),) = run["sessions"].items()
    assert entry["dataset_session_id"] == "one" and entry["transcript_sha256"]
    assert services.repository.get_session(sid).source == "dataset"


def test_eight_session_defaults_and_two_session_matrix(services):
    from copy import deepcopy

    source = services.datasets.read_json("datasets/synthetic/manifest.json")
    session = source["sessions"][0]
    source["sessions"] = []
    for number in range(8):
        sid = f"session-{number}"
        source["sessions"].append({**deepcopy(session), "session_id": sid})
        data = {**gold(), "session_id": sid}
        services.datasets.write_json(f"datasets/synthetic/{sid}/transcript.json", transcript())
        services.datasets.write_json(f"datasets/synthetic/{sid}/gold.json", data)
    services.datasets.write_json("datasets/synthetic/manifest.json", source)
    c = client(services=services)
    ids = [s["session_id"] for s in source["sessions"]]
    rid = start(c, input={"dataset_id": "synthetic", "session_ids": ids}).json()["run_id"]
    assert services.repository.get_run(rid)["total_units"] == 16
    rid = start(
        c,
        input={"dataset_id": "synthetic", "session_ids": ids[:2]},
        engines=["human", "miti", "oneshot-single"],
        selection=SEL2,
        repeats=3,
    ).json()["run_id"]
    assert services.repository.get_run(rid)["total_units"] == 26


def test_dataset_full_session_null_span_creates_human_only_run_done(services):
    source = services.datasets.read_json("datasets/synthetic/manifest.json")
    source["sessions"][0]["coded_span"] = None
    services.datasets.write_json("datasets/synthetic/manifest.json", source)
    response = start(client(services=services), engines=["human"], selection={})
    assert response.status_code == 200, response.text
    run = services.repository.get_run(response.json()["run_id"])
    assert run["status"] == "done" and run["total_units"] == 1
    ((sid, _),) = run["sessions"].items()
    assert services.repository.get_session(sid).coded_span is None


def test_dataset_session_without_gold_runs_without_human_unit(services):
    # LM-11: human is only auto-added when every selected session has gold.
    services.datasets.delete("datasets/synthetic/one/gold.json")
    response = start(client(services=services), engines=["miti"])
    assert response.status_code == 200, response.text
    run = services.repository.get_run(response.json()["run_id"])
    assert run["engines"] == ["miti"] and run["human"] is False and run["completed_units"] == 0


def test_dataset_runs_never_read_the_audio_bucket(services):
    services.audio_bucket.read_json = services.audio_bucket.write_json = None  # would raise
    assert start(client(services=services)).status_code == 200
