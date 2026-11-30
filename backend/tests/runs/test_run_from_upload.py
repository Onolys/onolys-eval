"""Run creation from saved uploads: speakers, readiness, gold and span."""

import pytest
from helpers.app import AUTH, client
from helpers.runs import queued, saved_upload, start
from helpers.uploads import transcript

from onolys_eval_backend.eval_sessions import read_transcript
from onolys_eval_backend.storage import read_json, write_json


@pytest.mark.parametrize("clients", [["Morgan"], ["Morgan", "Sam"]])
def test_named_text_upload_with_multiple_clients_runs_without_losing_speakers(services, clients):
    c = client(services=services)
    labels = ["Alex", *clients, "Alex", *clients]
    texts = ["synthetic clinician words " * 20, *[f"synthetic client {i} words" for i in range(len(clients))], "synthetic closing words", *[f"synthetic client {i} closing words" for i in range(len(clients))]]
    raw = "\n".join(f"{label}: {text}" for label, text in zip(labels, texts, strict=True))
    response = c.post(
        "/v1/uploads", headers=AUTH,
        files={"file": ("named-session.txt", raw.encode(), "text/plain")},
        data={"change_goal": "Synthetic change goal", "language": "en"},
    )
    assert response.status_code == 200, response.text
    upload = response.json()
    assert upload["status"] == "awaiting_speakers"
    upload_id = upload["upload_id"]
    selection = {"input": {"upload_id": upload_id}, "engines": ["oneshot-single"]}
    assert start(c, **selection).status_code == 409
    ready = c.post(
        f"/v1/uploads/{upload_id}/speakers", headers=AUTH,
        json={"clinician_speaker": "Alex"},
    )
    assert ready.status_code == 200 and ready.json()["status"] == "ready"
    uploaded = services.repository.get_upload(upload_id)
    confirmed = read_json(services.audio_bucket, uploaded["transcript_path"])
    assert [turn["speaker"] for turn in confirmed["turns"]] == labels
    assert [turn["text"] for turn in confirmed["turns"]] == [text.strip() for text in texts]
    assert [turn["role"] for turn in confirmed["turns"]] == ["clinician", *["client"] * len(clients), "clinician", *["client"] * len(clients)]
    response = start(c, **selection)
    assert response.status_code == 200, response.text
    rid = response.json()["runs"][0]["run_id"]
    ((sid, _),) = services.repository.get_run(rid)["sessions"].items()
    session = services.repository.get_session(sid)
    assert session.clinician_speaker == "Alex" and session.source == "upload"
    stored = read_transcript(services.blobs, services.repository.get_session(sid))
    assert stored.model_dump(mode="json") == confirmed
    assert services.repository.list_cells(rid) == []  # nothing runs at create time


@pytest.mark.parametrize("invalid_speakers", ["unresolved", "no_client"])
def test_run_still_rejects_unresolved_or_missing_client(services, invalid_speakers):
    saved_upload(services)
    data = transcript(roles=invalid_speakers != "unresolved")
    if invalid_speakers == "no_client":
        for turn in data["turns"]:
            turn.update(speaker="T", role="clinician")
    write_json(services.audio_bucket, "uploads/saved/transcript.json", data)
    response = start(client(services=services), input={"upload_id": "saved"}, engines=["miti"])
    assert response.status_code == 422
    assert services.repository.list_runs() == {} and queued(services) == []


def test_upload_readiness_and_override_snapshot(services):
    saved_upload(services, has_gold=True)
    c = client(services=services)
    response = start(
        c,
        input={"upload_id": "saved"},
        change_goal="override goal",
        language="fr",
        coded_span={"start_turn": 0, "end_turn": 1},
    )
    assert response.status_code == 200, response.text
    rid = response.json()["runs"][0]["run_id"]
    doc = services.repository.get_run(rid)
    assert (doc["change_goal"], doc["language"]) == ("override goal", "fr")
    assert doc["coded_span"] == {"start_turn": 0, "end_turn": 1}
    ((sid, entry),) = doc["sessions"].items()
    assert entry["dataset_session_id"] == "saved"
    session = services.repository.get_session(sid)
    assert session.change_goal == "override goal" and session.language == "fr"
    assert session.coded_span.model_dump() == {"start_turn": 0, "end_turn": 1}
    assert session.gold_ref is not None  # gold copied once (the compare-time reference)
    # The session snapshot is immutable: corrupting the upload cannot change it.
    write_json(services.audio_bucket, "uploads/saved/transcript.json", {"corrupted": True})
    assert read_transcript(services.blobs, services.repository.get_session(sid)) is not None
    services.repository.update_upload("saved", {"status": "awaiting_speakers"})
    assert start(c, input={"upload_id": "saved"}, engines=["miti"]).status_code == 409


def test_bad_upload_span_before_writes(services):
    saved_upload(services)
    before = services.audio_bucket.list_keys("")
    response = start(
        client(services=services),
        input={"upload_id": "saved"},
        engines=["miti"],
        coded_span={"start_turn": 0, "end_turn": 900},
    )
    assert response.status_code == 422
    assert services.audio_bucket.list_keys("") == before and services.repository.list_runs() == {}
