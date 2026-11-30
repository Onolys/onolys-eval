"""Signed-URL recording upload: start, then complete."""

import asyncio
import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_engine import MAX_CHANGE_GOAL_CHARS
from onolys_eval.gold import Gold
from pydantic import ValidationError

from onolys_eval_backend.constants import (
    MAX_AUDIO_BYTES,
    MAX_GOLD_BYTES,
    SIGNED_URL_TTL_S,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.storage import write_json
from onolys_eval_backend.uploads.common import bundle, error, read_upload, response, utc_now
from onolys_eval_backend.uploads.stt_state import ensure_audio_dispatch
from onolys_eval_backend.uploads.validation import AUDIO_TYPES, audio_matches, validate_gold

router = APIRouter()


@router.post("/v1/uploads/audio")
async def start_audio_upload(request: Request):
    """Direct-to-bucket recording upload: avoids Cloud Run's 32 MiB request cap and RAM use.

    JSON body: filename, content_type, size, optional change_goal, language, coded_span, gold.
    Returns a signed PUT target; the client then calls POST /v1/uploads/{id}/complete.
    """
    try:
        body = await request.json()
    except ValueError:
        error(422, "upload_invalid", "A JSON body is required.")
    if not isinstance(body, dict) or set(body) - {
        "filename", "content_type", "size", "change_goal", "language", "coded_span", "gold",
    }:
        error(422, "upload_invalid", "Invalid upload fields.")
    ext = Path(str(body.get("filename") or "")).suffix.lower()
    media = str(body.get("content_type") or "").split(";", 1)[0].strip().lower()
    if ext not in AUDIO_TYPES or (media and media not in AUDIO_TYPES[ext]):
        error(415, "unsupported_media_type", "Unsupported file type.")
    size = body.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 1:
        error(422, "upload_invalid", "The recording size is required.")
    if size > MAX_AUDIO_BYTES:
        error(413, "upload_too_large", "Input file exceeds the size limit.")
    change_goal, language = body.get("change_goal", ""), body.get("language", "en")
    if (
        not isinstance(change_goal, str)
        or not isinstance(language, str)
        or len(change_goal) > MAX_CHANGE_GOAL_CHARS
        or not 1 <= len(language) <= 64
    ):
        error(422, "upload_invalid", "Invalid change goal or language.")
    try:
        span = body.get("coded_span")
        if span is not None:
            from onolys_eval.contracts import CodedSpan
            from pydantic import TypeAdapter

            validated = TypeAdapter(CodedSpan).validate_python(span)
            span = validated.model_dump() if validated is not None else None
        gold = None
        if body.get("gold") is not None:
            if len(json.dumps(body["gold"])) > MAX_GOLD_BYTES:
                error(413, "upload_too_large", "Gold file exceeds the size limit.")
            gold = Gold.model_validate(body["gold"])
            validate_gold(gold, None)  # turn IDs are checked once the transcript exists
    except (ValidationError, ValueError, TypeError, RecursionError):
        error(422, "upload_invalid", "Invalid gold or coded span.")
    services = bundle(request)
    params = services.stt_params(language)
    uid = uuid4().hex
    prefix = f"{UPLOADS_PREFIX}/{uid}"
    content_type = media or sorted(AUDIO_TYPES[ext])[0]
    saved = {
        "name": Path(str(body["filename"])).name,
        "kind": "audio",
        "input_path": f"{prefix}/input{ext}",
        "transcript_path": f"{prefix}/transcript.json",
        "gold_path": f"{prefix}/gold.json" if gold else None,
        "has_gold": gold is not None,
        "change_goal": change_goal,
        "language": language,
        "coded_span": span,
        "content_type": content_type,
        "expected_size": size,
        "created_by": request.state.user_email,
        "created_at": utc_now().isoformat(),
        "status": "awaiting_upload",
        "speakers": [],
        "clinician_speaker": None,
        "stt_params": params.model_dump(mode="json"),
    }
    target = await asyncio.to_thread(
        services.audio_bucket.signed_upload,
        saved["input_path"],
        content_type,
        max_bytes=MAX_AUDIO_BYTES,
        expires_in=SIGNED_URL_TTL_S,
        min_bytes=1,
        create_only=True,
    )
    if gold:
        await asyncio.to_thread(
            write_json,
            services.audio_bucket,
            saved["gold_path"],
            gold.model_dump(mode="json", by_alias=True),
        )
    await asyncio.to_thread(services.repository.create_upload, uid, saved)
    return {
        **response(uid, saved),
        "upload": {"url": target.url, "method": target.method, "headers": target.headers},
    }


@router.post("/v1/uploads/{upload_id}/complete")
async def complete_audio_upload(upload_id: str, request: Request):
    saved = await read_upload(request, upload_id)
    if saved["status"] != "awaiting_upload":
        # Idempotent: a repeated call after success reports the current state.
        if saved["status"] in {"transcribing", "awaiting_speakers", "ready"}:
            if saved["status"] == "transcribing":
                await ensure_audio_dispatch(bundle(request), upload_id, saved)
            return response(upload_id, saved)
        error(409, "upload_not_ready", "This upload cannot be completed.")
    services = bundle(request)
    size = await asyncio.to_thread(services.audio_bucket.size, saved["input_path"])
    if size is None:
        error(409, "upload_missing", "The recording has not been uploaded yet.")
    ext = Path(saved["input_path"]).suffix
    head = b""
    if 0 < size <= MAX_AUDIO_BYTES:
        head = await asyncio.to_thread(services.audio_bucket.read_range, saved["input_path"], 0, 16)
    if not 0 < size <= MAX_AUDIO_BYTES or not audio_matches(ext, head):
        failed = {
            "status": "failed",
            "error": {
                "code": "audio_invalid", "message": "Audio bytes do not match the file type."
            },
        }
        changed = await asyncio.to_thread(
            services.repository.transition_upload, upload_id, "awaiting_upload", failed
        )
        if not changed:
            return response(upload_id, await read_upload(request, upload_id))
        error(422, "audio_invalid", "Audio bytes do not match the file type.")
    updates = {"status": "transcribing", "transcribing_since": utc_now().isoformat()}
    transitioned = await asyncio.to_thread(
        services.repository.transition_upload, upload_id, "awaiting_upload", updates
    )
    if not transitioned:
        current = await read_upload(request, upload_id)
        if current["status"] == "transcribing":
            await ensure_audio_dispatch(services, upload_id, current)
        return response(upload_id, current)
    await ensure_audio_dispatch(services, upload_id, saved)
    return response(upload_id, {**saved, **updates})
