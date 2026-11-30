"""Run creation from dataset sessions: launch expansion into per-combo runs."""

from copy import deepcopy

from helpers.app import client
from helpers.runs import SEL2, queued, start
from helpers.uploads import gold, transcript
from onolys_api.data.local_blobs import LocalBlobStore

from onolys_eval_backend.storage import read_json, write_json


def test_expansion_one_run_per_engine_and_combo_with_immutable_provenance(services):
    c = client(services=services)
    response = start(
        c,
        engines=["miti", "oneshot-single"],
        selection=SEL2,
        repeats=3,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"launch_id", "runs"} and len(body["runs"]) == 4
    assert {(r["engine"], r["combo_key"]) for r in body["runs"]} == {
        (e, f"claude/claude-sonnet-5-5/{x}")
        for e in ("miti", "oneshot-single") for x in ("low", "high")
    }
    docs = [services.repository.get_run(r["run_id"]) for r in body["runs"]]
    assert {d["launch_id"] for d in docs} == {body["launch_id"]}
    # 1 session x 3 repeats per run; no Human unit anywhere.
    assert all(d["total_units"] == 3 and d["completed_units"] == 0 for d in docs)
    assert [t["kind"] for t in queued(services)] == ["tick"] * 4
    assert all(d["created_by"] == "alice@example.com" for d in docs)
    doc = next(d for d in docs if d["engine"] == "oneshot-single")
    assert doc["protocol_version"] and doc["engine_git_sha"] and doc["eval_git_sha"]
    ((sid, entry),) = doc["sessions"].items()
    assert entry["dataset_session_id"] == "one" and entry["transcript_sha256"]
    assert services.repository.get_session(sid).source == "dataset"


def test_two_models_three_sessions_make_two_runs_with_one_launch_id(services):
    source = read_json(services.datasets, "datasets/synthetic/manifest.json")
    session = source["sessions"][0]
    source["sessions"] = []
    for number in range(3):
        sid = f"s{number}"
        source["sessions"].append({**deepcopy(session), "session_id": sid})
        write_json(services.datasets, f"datasets/synthetic/{sid}/transcript.json", transcript())
    write_json(services.datasets, "datasets/synthetic/manifest.json", source)
    selection = {
        "models": ["claude", "openai"],
        "tiers": ["claude-sonnet-5-5", "gpt-6.1-terra"],
        "efforts": ["low"],
    }
    ids = [s["session_id"] for s in source["sessions"]]
    response = start(
        client(services=services),
        input={"dataset_id": "synthetic", "session_ids": ids},
        selection=selection, repeats=3, name="N", description="D",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    docs = [services.repository.get_run(r["run_id"]) for r in body["runs"]]
    assert len(docs) == 2 and {d["launch_id"] for d in docs} == {body["launch_id"]}
    assert {d["combo_key"] for d in docs} == {
        "claude/claude-sonnet-5-5/low", "openai/gpt-6.1-terra/low"}
    assert all(len(d["sessions"]) == 3 and d["session_count"] == 3 for d in docs)
    assert all((d["name"], d["description"]) == ("N", "D") for d in docs)
    assert sum(d["total_units"] for d in docs) == 2 * 3 * 3
    assert len(queued(services)) == 2


def test_eight_session_defaults_and_two_session_matrix(services):
    source = read_json(services.datasets, "datasets/synthetic/manifest.json")
    session = source["sessions"][0]
    source["sessions"] = []
    for number in range(8):
        sid = f"session-{number}"
        source["sessions"].append({**deepcopy(session), "session_id": sid})
        write_json(services.datasets, f"datasets/synthetic/{sid}/transcript.json", transcript())
        write_json(services.datasets, f"datasets/synthetic/{sid}/gold.json", {**gold(), "session_id": sid})
    write_json(services.datasets, "datasets/synthetic/manifest.json", source)
    c = client(services=services)
    ids = [s["session_id"] for s in source["sessions"]]
    body = start(c, input={"dataset_id": "synthetic", "session_ids": ids}).json()
    assert [services.repository.get_run(r["run_id"])["total_units"] for r in body["runs"]] == [8]
    body = start(
        c,
        input={"dataset_id": "synthetic", "session_ids": ids[:2]},
        engines=["miti", "oneshot-single"],
        selection=SEL2,
        repeats=3,
    ).json()
    totals = [services.repository.get_run(r["run_id"])["total_units"] for r in body["runs"]]
    assert totals == [6] * 4


def test_dataset_full_session_null_span_is_pinned_as_null(services):
    source = read_json(services.datasets, "datasets/synthetic/manifest.json")
    source["sessions"][0]["coded_span"] = None
    write_json(services.datasets, "datasets/synthetic/manifest.json", source)
    response = start(client(services=services))
    assert response.status_code == 200, response.text
    run = services.repository.get_run(response.json()["runs"][0]["run_id"])
    ((sid, _),) = run["sessions"].items()
    assert services.repository.get_session(sid).coded_span is None


def test_dataset_session_without_gold_still_runs(services):
    services.datasets.delete("datasets/synthetic/one/gold.json")
    response = start(client(services=services))
    assert response.status_code == 200, response.text
    run = services.repository.get_run(response.json()["runs"][0]["run_id"])
    assert run["engine"] == "miti" and run["completed_units"] == 0


def test_dataset_runs_never_read_the_audio_bucket(services, tmp_path):
    audio = LocalBlobStore(tmp_path / "audio-only")
    services.audio_bucket = audio

    def forbidden(*args, **kwargs):
        raise AssertionError("A dataset run must use the dataset store for source blobs")

    audio.get_bytes = audio.put_bytes = forbidden
    assert start(client(services=services)).status_code == 200
