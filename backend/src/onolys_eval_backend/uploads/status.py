"""Upload status polling and clinician speaker choice."""

import asyncio
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_api.transcription.transcript import (
    validate_transcript_input,
)

from onolys_eval_backend.constants import (
    TRANSCRIBE_DEADLINE_S,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.storage import read_json, write_json
from onolys_eval_backend.uploads.common import (
    bundle,
    discard_candidate,
    error,
    read_upload,
    response,
    utc_now,
)
from onolys_eval_backend.uploads.stt_state import TRANSCRIBE_TIMEOUT, stt_job, transition
from onolys_eval_backend.uploads.validation import transcript_metadata

router = APIRouter()


@router.get("/v1/uploads/{upload_id}")
async def get_upload(upload_id: str, request: Request):
    saved = await read_upload(request, upload_id)
    if saved["status"] == "transcribing" and (
        utc_now() - stt_job(saved).queued_at
    ).total_seconds() > TRANSCRIBE_DEADLINE_S:
        # Reconcile a chain whose last poll was lost: the budget, not a task, ends it.
        changed = await transition(bundle(request), upload_id, stt_job(saved), TRANSCRIBE_TIMEOUT)
        saved = ({**saved, **TRANSCRIBE_TIMEOUT} if changed
                 else await read_upload(request, upload_id))
    return response(upload_id, saved)


@router.post("/v1/uploads/{upload_id}/speakers")
async def pick_speaker(upload_id: str, request: Request):
    saved = await read_upload(request, upload_id)
    if saved["status"] not in {"ready", "awaiting_speakers"}:
        error(409, "upload_not_ready", "Transcription is not ready.")
    try:
        body = await request.json()
    except ValueError:
        error(422, "speaker_invalid", "Choose an observed speaker.")
    speaker = body.get("clinician_speaker") if isinstance(body, dict) else None
    if not isinstance(speaker, str) or speaker not in {row["speaker"] for row in saved["speakers"]}:
        error(422, "speaker_invalid", "Choose an observed speaker.")
    services = bundle(request)
    transcript = validate_transcript_input(
        await asyncio.to_thread(read_json, services.audio_bucket, saved["transcript_path"])
    )
    transcript = transcript.model_copy(
        update={
            "turns": [
                turn.model_copy(
                    update={"role": "clinician" if turn.speaker == speaker else "client"}
                )
                for turn in transcript.turns
            ]
        }
    )
    metadata = transcript_metadata(transcript)
    await asyncio.to_thread(
        write_json,
        services.audio_bucket,
        path := f"{UPLOADS_PREFIX}/{upload_id}/transcripts/{uuid4().hex}.json",
        transcript.model_dump(mode="json"),
    )
    metadata["transcript_path"] = path
    changed = await asyncio.to_thread(
        services.repository.transition_upload, upload_id, saved["status"], metadata,
        match={"transcript_path": saved["transcript_path"],
               "clinician_speaker": saved.get("clinician_speaker")},
    )
    if changed:
        return response(upload_id, {**saved, **metadata})
    await discard_candidate(services.audio_bucket, path)
    current = await read_upload(request, upload_id)
    if current["status"] == "ready" and current.get("clinician_speaker") == speaker:
        return response(upload_id, current)
    error(409, "speaker_conflict", "The speaker choice changed. Reload the upload and try again.")
