"""Persisted STT job state shared by the upload routes and the poll task."""

import asyncio
from datetime import datetime

from onolys_api.transcription.chain import SttJob


def stt_job(saved) -> SttJob:
    """The persisted STT job: the time budget starts when transcription was queued."""
    until = saved.get("stt_start_until")
    return SttJob(
        queued_at=datetime.fromisoformat(saved.get("transcribing_since") or saved["created_at"]),
        handle=saved.get("stt_handle"),
        start_owner=saved.get("stt_start_owner"),
        start_until=datetime.fromisoformat(until) if until else None,
    )


TRANSCRIBE_TIMEOUT = {
    "status": "failed",
    "error": {"code": "transcription_timeout", "message": "Transcription timed out."},
}


async def transition(services, uid, job, updates):
    """Apply `updates` only while the stored STT fields still equal `job`."""
    match = {
        "stt_handle": job.handle, "stt_start_owner": job.start_owner,
        "stt_start_until": job.start_until.isoformat() if job.start_until else None,
    }
    return await asyncio.to_thread(
        services.repository.transition_upload, uid, "transcribing", updates, match=match
    )


async def ensure_audio_dispatch(services, upload_id, saved):
    if saved.get("initial_task_enqueued"):
        return
    # A stable task id closes the enqueue/record window, including concurrent completes.
    await asyncio.to_thread(
        services.queue.enqueue, "transcribe", {"upload_id": upload_id},
        task_id=f"upload-{upload_id}",
    )
    await asyncio.to_thread(
        services.repository.update_upload, upload_id, {"initial_task_enqueued": True}
    )
