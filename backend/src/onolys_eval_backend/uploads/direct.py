"""Direct multipart upload of a transcript or recording."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Request
from onolys_api.transcription.transcript import (
    TranscriptInputError,
    parse_transcript_txt,
    validate_transcript_input,
)
from onolys_engine import MAX_CHANGE_GOAL_CHARS, InvalidCodedSpan, SessionTooLong
from onolys_eval.gold import Gold
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from onolys_eval_backend.constants import (
    MAX_GOLD_BYTES,
    MAX_MULTIPART_AUDIO_BYTES,
    MAX_TRANSCRIPT_BYTES,
    UPLOADS_PREFIX,
)
from onolys_eval_backend.storage import write_json
from onolys_eval_backend.uploads.common import bundle, error, response, utc_now
from onolys_eval_backend.uploads.stt_state import ensure_audio_dispatch
from onolys_eval_backend.uploads.validation import (
    AUDIO_TYPES,
    audio_matches,
    bounded_form,
    transcript_metadata,
    validate_gold,
    validate_span,
)

router = APIRouter()


@router.post("/v1/uploads")
async def upload(request: Request):
    form = await bounded_form(request)
    try:
        if len(form) != len(form.multi_items()) or set(form) - {
            "file",
            "gold",
            "change_goal",
            "language",
            "coded_span",
        }:
            error(422, "upload_invalid", "Invalid upload fields.")
        file, gold_file = form.get("file"), form.get("gold")
        if not isinstance(file, UploadFile) or (
            gold_file is not None and not isinstance(gold_file, UploadFile)
        ):
            error(422, "upload_invalid", "An input file is required.")
        ext = Path(file.filename or "").suffix.lower()
        media = (file.content_type or "").split(";", 1)[0].strip().lower()
        allowed = {".json": {"application/json"}, ".txt": {"text/plain"}, **AUDIO_TYPES}
        if ext not in allowed or (media and media not in allowed[ext]):
            error(415, "unsupported_media_type", "Unsupported file type.")
        is_audio = ext in AUDIO_TYPES
        limit = MAX_MULTIPART_AUDIO_BYTES if is_audio else MAX_TRANSCRIPT_BYTES
        raw = await file.read(limit + 1)
        if len(raw) > limit:
            error(
                413,
                "upload_too_large",
                "Input file exceeds the size limit."
                if not is_audio
                else "Recording is too large for this upload; use the direct upload.",
            )
        if not raw:
            error(422, "upload_invalid", "The input file is empty.")
        change_goal, language = form.get("change_goal", ""), form.get("language", "en")
        if (
            not isinstance(change_goal, str)
            or not isinstance(language, str)
            or len(change_goal) > MAX_CHANGE_GOAL_CHARS
            or not 1 <= len(language) <= 64
        ):
            error(422, "upload_invalid", "Invalid change goal or language.")
        span_value = form.get("coded_span")
        span = json.loads(span_value) if span_value else None
        # Validate shape now, and bounds against the real transcript before it is ready.
        if span is not None:
            from onolys_eval.contracts import CodedSpan
            from pydantic import TypeAdapter

            validated_span = TypeAdapter(CodedSpan).validate_python(span)
            span = validated_span.model_dump() if validated_span is not None else None
        transcript = None
        if not is_audio:
            transcript = (
                parse_transcript_txt(raw)
                if ext == ".txt"
                else validate_transcript_input(json.loads(raw))
            )
            validate_span(transcript, span)
            metadata = transcript_metadata(transcript)
        else:
            if not audio_matches(ext, raw[:16]):
                error(422, "audio_invalid", "Audio bytes do not match the file type.")
            metadata = {"status": "transcribing", "speakers": [], "clinician_speaker": None}
        gold = None
        if gold_file is not None:
            gold_raw = await gold_file.read(MAX_GOLD_BYTES + 1)
            if len(gold_raw) > MAX_GOLD_BYTES:
                error(413, "upload_too_large", "Gold file exceeds the size limit.")
            gold = Gold.model_validate_json(gold_raw)
            validate_gold(gold, transcript)
        services = bundle(request)
        params = services.stt_params(language) if is_audio else None
        uid = uuid4().hex
        prefix = f"{UPLOADS_PREFIX}/{uid}"
        saved = {
            "name": Path(file.filename or "input").name,
            "kind": "audio" if is_audio else "transcript",
            "input_path": f"{prefix}/input{ext}",
            "transcript_path": f"{prefix}/transcript.json",
            "gold_path": f"{prefix}/gold.json" if gold else None,
            "has_gold": gold is not None,
            "change_goal": change_goal,
            "language": language,
            "coded_span": span,
            "content_type": media or sorted(allowed[ext])[0],
            "created_by": request.state.user_email,
            "created_at": datetime.now(UTC).isoformat(),
            **metadata,
        }
        if params:
            saved["stt_params"] = params.model_dump(mode="json")
        if is_audio:
            saved["transcribing_since"] = utc_now().isoformat()
        # Blocking client calls run off the event loop so other requests keep flowing.
        await asyncio.to_thread(
            services.audio_bucket.put_bytes, saved["input_path"], raw,
            content_type=saved["content_type"]
        )
        if gold:
            await asyncio.to_thread(
                write_json,
                services.audio_bucket,
                saved["gold_path"],
                gold.model_dump(mode="json", by_alias=True),
            )
        if transcript:
            await asyncio.to_thread(
                write_json,
                services.audio_bucket,
                saved["transcript_path"],
                transcript.model_dump(mode="json"),
            )
        await asyncio.to_thread(services.repository.create_upload, uid, saved)
        if is_audio:
            await ensure_audio_dispatch(services, uid, saved)
        return response(uid, saved)
    except (
        TranscriptInputError,
        InvalidCodedSpan,
        SessionTooLong,
        ValidationError,
        ValueError,
        UnicodeDecodeError,
        RecursionError,
        TypeError,
    ):
        error(422, "upload_invalid", "Invalid transcript, gold, or coded span.")
    finally:
        await form.close()
