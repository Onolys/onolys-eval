"""Multipart upload of transcripts, text and gold: persistence, limits and validation."""

import json

import pytest
from helpers.app import AUTH, client
from helpers.uploads import gold, transcript, upload
from onolys_engine import MAX_CHANGE_GOAL_CHARS

from onolys_eval_backend.constants import MAX_BODY_BYTES
from onolys_eval_backend.storage import read_json


@pytest.mark.parametrize(
    "name,mime,data",
    [
        ("session.json", "application/json", None),
        ("session.txt", "text/plain", ("T: " + "hello " * 55 + "\nC: yes").encode()),
    ],
)
def test_transcripts_persist_v1_and_infer_roles(services, name, mime, data):
    c = client(services=services)
    response = upload(c, name, data, mime, data={"change_goal": "test goal", "language": "en"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready" and not body["has_gold"]
    saved = services.repository.get_upload(body["upload_id"])
    assert saved["created_by"] == "alice@example.com"
    assert saved["change_goal"] == "test goal"
    actual = read_json(services.audio_bucket, saved["transcript_path"])
    assert actual["turns"][0]["role"] == "clinician"
    assert services.enqueued == []
    assert c.get(f"/v1/uploads/{body['upload_id']}", headers=AUTH).json() == body


def test_unknown_speakers_need_observed_pick(services):
    c = client(services=services)
    body = upload(c, raw=json.dumps(transcript(False)).encode()).json()
    assert body["status"] == "awaiting_speakers"
    assert body["speakers"][0] == {"speaker": "T", "samples": [transcript()["turns"][0]["text"]]}
    path = f"/v1/uploads/{body['upload_id']}/speakers"
    assert c.post(path, headers=AUTH, json={"clinician_speaker": "invented"}).status_code == 422
    assert c.post(path, headers=AUTH, json={"clinician_speaker": "T"}).json()["status"] == "ready"
    saved = services.repository.get_upload(body["upload_id"])
    assert read_json(services.audio_bucket, saved["transcript_path"])["turns"][1]["role"] == "client"


@pytest.mark.parametrize(
    "name,mime,data,extra,status",
    [
        ("x.exe", "application/octet-stream", b"bad", {}, 415),
        ("x.json", "application/json", b"secret bad json", {}, 422),
        ("x.mp3", "audio/mpeg", b"not audio", {}, 422),
        ("x.json", "application/json", None, {"coded_span": '{"start_turn":0,"end_turn":99}'}, 422),
    ],
)
def test_invalid_upload_has_no_writes(services, name, mime, data, extra, status):
    response = upload(client(services=services), name, data, mime, data=extra)
    assert response.status_code == status
    assert "secret" not in response.text
    assert services.audio_bucket.list_keys("") == [] and services.enqueued == []


def test_bad_gold_before_any_write(services):
    c = client(services=services)
    response = c.post(
        "/v1/uploads",
        headers=AUTH,
        files={
            "file": ("ok.json", json.dumps(transcript()), "application/json"),
            "gold": ("gold.json", b'{"PHI":"secret"}', "application/json"),
        },
    )
    assert response.status_code == 422 and "secret" not in response.text
    assert services.audio_bucket.list_keys("") == [] and services.enqueued == []


def test_body_and_file_limits(services, monkeypatch):
    from onolys_eval_backend.uploads import direct, validation

    monkeypatch.setattr(validation, "MAX_BODY_BYTES", 100)
    response = upload(client(services=services))
    assert response.status_code == 413
    assert services.audio_bucket.list_keys("") == []
    monkeypatch.setattr(validation, "MAX_BODY_BYTES", 100000)
    monkeypatch.setattr(direct, "MAX_TRANSCRIPT_BYTES", 10)
    assert upload(client(services=services)).status_code == 413
    assert services.audio_bucket.list_keys("") == []


@pytest.mark.parametrize("invalid", [None, "id", "span"])
def test_gold_validates_ids_and_span_before_writes(services, invalid):
    data = gold()
    if invalid == "id":
        data["utterance_codes"][0]["turn_id"] = "unknown"
    if invalid == "span":
        data["coded_span"]["end_turn"] = 999
    response = client(services=services).post(
        "/v1/uploads",
        headers=AUTH,
        files={
            "file": ("session.json", json.dumps(transcript()), "application/json"),
            "gold": ("gold.json", json.dumps(data), "application/json"),
        },
    )
    if invalid:
        assert response.status_code == 422
        assert services.audio_bucket.list_keys("") == []
    else:
        assert response.status_code == 200
        assert response.json()["has_gold"] is True
        saved = services.repository.get_upload(response.json()["upload_id"])
        assert read_json(services.audio_bucket, saved["gold_path"])["schema"] == "gold.v1"


def test_streamed_body_limit_without_content_length(services, monkeypatch):
    from onolys_eval_backend.uploads import validation

    monkeypatch.setattr(validation, "MAX_BODY_BYTES", 100)
    chunks = [
        b'--boundary\r\nContent-Disposition: form-data; name="file"; filename="x.txt"\r\n',
        b"Content-Type: text/plain\r\n\r\n" + b"x" * 1000 + b"\r\n--boundary--\r\n",
    ]
    response = client(services=services).post(
        "/v1/uploads",
        headers={**AUTH, "Content-Type": "multipart/form-data; boundary=boundary"},
        content=iter(chunks),
    )
    assert response.status_code == 413
    assert services.audio_bucket.list_keys("") == []


def test_named_text_speakers_and_explicit_span(services):
    raw = ("Alex: " + "actual words " * 30 + "\nMorgan: yes").encode()
    response = upload(
        client(services=services),
        "session.txt",
        raw,
        "text/plain",
        data={"coded_span": '{"start_turn": 0, "end_turn": 1}'},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "awaiting_speakers"
    assert [row["speaker"] for row in body["speakers"]] == ["Alex", "Morgan"]
    assert services.repository.get_upload(body["upload_id"])["coded_span"] == {
        "start_turn": 0,
        "end_turn": 1,
    }


def test_change_goal_limit_matches_run_request(services):
    c = client(services=services)
    assert upload(c, data={"change_goal": "g" * MAX_CHANGE_GOAL_CHARS}).status_code == 200
    assert upload(c, data={"change_goal": "g" * (MAX_CHANGE_GOAL_CHARS + 1)}).status_code == 422


def test_multipart_audio_over_cloud_run_cap_gets_json_error(services, monkeypatch):
    from onolys_eval_backend.uploads import direct

    monkeypatch.setattr(direct, "MAX_MULTIPART_AUDIO_BYTES", 10)
    response = upload(client(services=services), "x.wav", b"RIFF\x00\x00\x00\x00WAVEdata", "audio/wav")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "upload_too_large"
    assert MAX_BODY_BYTES < 32 * 1024 * 1024
