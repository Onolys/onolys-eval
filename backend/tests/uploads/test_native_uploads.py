"""Upload jobs persist claims and use the shared provider-neutral STT poll step."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from google.api_core.exceptions import ServiceUnavailable
from onolys_api.transcription import SttParams
from onolys_api.transcription.chain import SttEnqueueError

from onolys_eval_backend.storage import read_json
from onolys_eval_backend.task_dispatch import bind_local_tasks
from onolys_eval_backend.uploads.transcribe import dispatch_transcribe

pytestmark = pytest.mark.emulator


def seed(services):
    uid = uuid4().hex
    saved = {
        "status": "transcribing", "has_gold": False,
        "created_at": datetime.now(UTC).isoformat(),
        "transcribing_since": datetime.now(UTC).isoformat(),
        "input_path": f"eval-uploads/{uid}/input.wav", "content_type": "audio/wav",
        "stt_params": SttParams(provider="fixture", model="fixture", language="en").model_dump(),
    }
    services.repository.create_upload(uid, saved)
    services.blobs.put_bytes(saved["input_path"], b"RIFFfixture", "audio/wav")
    return uid


def test_local_queue_drives_start_and_poll_with_one_cached_fixture_adapter(native_services):
    services = native_services
    uid = seed(services)
    bind_local_tasks(services)
    services.queue.enqueue("transcribe", {"upload_id": uid}, task_id=f"upload-{uid}")
    services.queue.transport.drain()
    saved = services.repository.get_upload(uid)
    assert saved["status"] in {"awaiting_speakers", "ready"}
    assert saved["stt_handle"] and saved["stt_run"]["provider"] == "fixture"
    assert read_json(services.audio_bucket, saved["transcript_path"])["turns"]
    assert services.stt_factory("fixture").submits == 1
    asyncio.run(dispatch_transcribe(services, {"upload_id": uid}))
    assert services.stt_factory("fixture").submits == 1


def test_next_delivery_exists_before_provider_poll(native_services, monkeypatch):
    services = native_services
    uid = seed(services)
    asyncio.run(dispatch_transcribe(services, {"upload_id": uid}))
    adapter = services.stt_factory("fixture")
    original = adapter.poll
    observed = []

    async def poll(handle):
        observed.append(any(task.task_id == f"upload-{uid}-poll-2"
                            for task in services.queue.transport.pending))
        return await original(handle)

    monkeypatch.setattr(adapter, "poll", poll)
    asyncio.run(dispatch_transcribe(services, {"upload_id": uid, "n": 1}))
    assert observed == [True]


def test_enqueue_outage_preserves_handle_for_retry(native_services, monkeypatch):
    services = native_services
    uid = seed(services)
    original = services.queue.enqueue

    def unavailable(*args, **kwargs):
        raise ServiceUnavailable("queue unavailable")

    monkeypatch.setattr(services.queue, "enqueue", unavailable)
    with pytest.raises(SttEnqueueError):
        asyncio.run(dispatch_transcribe(services, {"upload_id": uid}))
    saved = services.repository.get_upload(uid)
    assert saved["status"] == "transcribing" and saved["stt_handle"]
    assert services.stt_factory("fixture").submits == 1
    monkeypatch.setattr(services.queue, "enqueue", original)
    asyncio.run(dispatch_transcribe(services, {"upload_id": uid}))
    assert services.stt_factory("fixture").submits == 1
