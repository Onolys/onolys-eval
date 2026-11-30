"""Asynchronous transcription task: one poll per delivery."""

import asyncio
from dataclasses import replace
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_api.transcription import AudioRef, SttCompletion, SttParams
from onolys_api.transcription.chain import SttEnqueueError, SttPollChain
from onolys_api.transcription.transcript import (
    validate_transcript_input,
)
from onolys_eval.gold import Gold

from onolys_eval_backend.constants import (
    TRANSCRIBE_DEADLINE_S,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.storage import read_json, write_json
from onolys_eval_backend.uploads.common import bundle, discard_candidate, error, utc_now
from onolys_eval_backend.uploads.stt_state import TRANSCRIBE_TIMEOUT, stt_job, transition
from onolys_eval_backend.uploads.validation import transcript_metadata, validate_gold, validate_span

router = APIRouter()


async def _finish_transcription(services, uid, job, saved, complete: SttCompletion):
    transcript = validate_transcript_input(complete.transcript.model_dump(mode="json"))
    validate_span(transcript, saved.get("coded_span"))
    if saved["has_gold"]:
        validate_gold(Gold.model_validate(await asyncio.to_thread(
            read_json, services.audio_bucket, saved["gold_path"]
        )), transcript)
    metadata = transcript_metadata(transcript)
    await asyncio.to_thread(
        write_json,
        services.audio_bucket,
        path := f"{UPLOADS_PREFIX}/{uid}/transcripts/{uuid4().hex}.json",
        transcript.model_dump(mode="json"),
    )
    changed = await transition(
        services, uid, job,
        {**metadata, "transcript_path": path, "stt_run": complete.run.model_dump(mode="json")},
    )
    if not changed:
        await discard_candidate(services.audio_bucket, path)


async def dispatch_transcribe(services, body: dict):
    """Resume the persisted upload operation; each delivery performs at most one poll."""
    uid = body.get("upload_id") if isinstance(body, dict) else None
    n = body.get("n", 0) if isinstance(body, dict) else None
    if (not isinstance(uid, str) or not uid or not isinstance(n, int)
            or isinstance(n, bool) or n < 0):
        error(422, "task_invalid", "An upload ID and poll number are required.")
    saved = await asyncio.to_thread(services.repository.get_upload, uid)
    if saved is None or saved["status"] != "transcribing":
        return {"status": "ok"}
    job = current = stt_job(saved)

    async def claim_start(stored, owner, until):
        nonlocal current
        claimed = await transition(
            services, uid, stored,
            {"stt_start_owner": owner, "stt_start_until": until.isoformat()},
        )
        if claimed:
            current = replace(stored, start_owner=owner, start_until=until)
        return claimed

    async def publish_handle(stored, handle):
        nonlocal current
        published = await transition(
            services, uid, stored, {"stt_handle": handle, "stt_start_until": None}
        )
        if published:
            current = replace(stored, handle=handle, start_until=None)
        return published

    async def enqueue(next_n, delay_s, name):
        await asyncio.to_thread(
            services.queue.enqueue, "transcribe", {"upload_id": uid, "n": next_n},
            delay_seconds=delay_s, task_id=f"upload-{uid}-{name}",
        )

    try:
        params = SttParams.model_validate(saved["stt_params"])
        adapter = services.stt_factory(params.provider)

        async def start():
            uri = services.blobs.uri(saved["input_path"])
            audio = AudioRef(uri=uri, mime=saved["content_type"])
            return await adapter.start(audio, params)

        chain = SttPollChain(
            adapter, budget_s=TRANSCRIBE_DEADLINE_S, claim_start=claim_start,
            publish_handle=publish_handle, enqueue=enqueue, now=utc_now,
        )
        delivery = await chain.deliver(job, n, start)
        if delivery.state == "expired":
            await transition(services, uid, current, TRANSCRIBE_TIMEOUT)
        elif delivery.state == "done":
            await _finish_transcription(services, uid, current, saved, delivery.completion)
    except SttEnqueueError:
        raise  # Delivery stays retryable; it must not become a provider failure.
    except Exception:
        await transition(services, uid, current, {
            "status": "failed",
            "error": {"code": "transcription_failed", "message": "Transcription failed."},
        })
    return {"status": "ok"}


@router.post("/tasks/transcribe")
async def transcribe_task(request: Request):
    try:
        body = await request.json()
    except ValueError:
        error(422, "task_invalid", "An upload ID is required.")
    return await dispatch_transcribe(bundle(request), body)
