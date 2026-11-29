"""The persisted STT poll chain: failures, retries and the time budget."""

from fastapi.testclient import TestClient
from helpers.app import AUTH, client
from helpers.uploads import upload

from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.constants import TRANSCRIBE_DEADLINE_S


def test_stt_error_is_safe_terminal_failure(services):
    async def fail(*args):
        raise ValueError("PHI secret")

    services.stt.start = fail
    c = client(services=services)
    uid = upload(c, "x.mp3", b"ID3abc", "audio/mpeg").json()["upload_id"]
    assert (
        c.post("/tasks/transcribe", headers=AUTH, json={"upload_id": uid}).status_code
        == 200
    )
    response = c.get(f"/v1/uploads/{uid}", headers=AUTH)
    assert response.json()["status"] == "failed" and "secret" not in response.text


def test_queue_failure_retries_persisted_stt_handle(services):
    c = client(services=services)
    uid = upload(c, "x.mp3", b"ID3abc", "audio/mpeg").json()["upload_id"]
    real_enqueue = services.queue.enqueue

    def unavailable(*args, **kwargs):
        raise RuntimeError("unavailable")

    services.queue.enqueue = unavailable
    from helpers.app import ENV, TASK_CLAIMS, Verifier

    from onolys_eval_backend import create_app

    c = TestClient(
        create_app(EvalConfig(**ENV), services=services, task_verifier=Verifier(TASK_CLAIMS)),
        raise_server_exceptions=False,
    )
    path = "/tasks/transcribe"
    assert c.post(path, headers=AUTH, json={"upload_id": uid}).status_code == 500
    assert services.repository.get_upload(uid)["status"] == "transcribing"
    services.queue.enqueue = real_enqueue
    assert c.post(path, headers=AUTH, json={"upload_id": uid}).status_code == 200
    assert len(services.stt.starts) == 1 and services.stt.polls == ["opaque-handle"]


def test_endlessly_pending_transcription_stops_at_deadline(services, clock):
    c = client(services=services)
    uid = upload(c, "x.mp3", b"ID3abc", "audio/mpeg").json()["upload_id"]

    def task():
        return c.post("/tasks/transcribe", headers=AUTH, json={"upload_id": uid})

    task()  # start
    for _ in range(3):  # fake provider stays pending across fresh deliveries
        clock.advance(60)
        assert task().status_code == 200
    enqueued = len(services.enqueued)
    assert services.repository.get_upload(uid)["status"] == "transcribing"
    clock.advance(TRANSCRIBE_DEADLINE_S - 180)  # exactly the budget: still pending expires
    assert task().status_code == 200
    saved = services.repository.get_upload(uid)
    assert saved["status"] == "failed" and saved["error"]["code"] == "transcription_timeout"
    assert len(services.enqueued) == enqueued  # the chain ended: nothing re-enqueued
    services.stt.complete = True
    assert task().status_code == 200 and services.repository.get_upload(uid)["status"] == "failed"
