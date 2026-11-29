"""Upload validation: audio types and signatures, transcript and gold checks, bounded multipart."""

from onolys_api.transcription.transcript import (
    inferred_clinician_speaker,
)
from onolys_engine import CodedSpan, Engine
from onolys_eval.constants import DEFAULT_EVALUATION
from starlette.formparsers import MultiPartException, MultiPartParser

from onolys_eval_backend.constants import (
    MAX_BODY_BYTES,
)
from onolys_eval_backend.uploads.common import error

AUDIO_TYPES = {
    ".mp3": {"audio/mpeg", "audio/mp3", "audio/x-mp3", "audio/mpeg3"},
    ".wav": {"audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"},
    ".m4a": {"audio/mp4", "audio/x-m4a", "audio/m4a"},
    ".webm": {"audio/webm"},
    ".ogg": {"audio/ogg", "application/ogg"},
}


def transcript_metadata(transcript):
    clinician = inferred_clinician_speaker(transcript)
    speakers = {}
    for turn in transcript.turns:
        samples = speakers.setdefault(turn.speaker, [])
        if len(samples) < 3:
            samples.append(turn.text)
    return {
        "status": "ready" if clinician else "awaiting_speakers",
        "clinician_speaker": clinician,
        "speakers": [{"speaker": label, "samples": samples} for label, samples in speakers.items()],
    }


def validate_span(transcript, span):
    Engine.load(DEFAULT_EVALUATION).check_input(
        transcript, CodedSpan.model_validate(span) if span is not None else None
    )


def validate_gold(gold, transcript):
    if transcript is None:
        return
    validate_span(transcript, gold.coded_span.model_dump() if gold.coded_span else None)
    ids = {turn.id for turn in transcript.turns}
    if any(row.turn_id not in ids for row in gold.utterance_codes or []):
        error(422, "gold_invalid", "Gold refers to an unknown transcript turn.")


def audio_matches(ext, head):
    return {
        ".wav": head[:4] == b"RIFF" and head[8:12] == b"WAVE",
        ".mp3": head[:3] == b"ID3" or (len(head) >= 2 and head[0] == 255 and head[1] & 224 == 224),
        ".m4a": head[4:8] == b"ftyp",
        ".webm": head[:4] == b"\x1aE\xdf\xa3",
        ".ogg": head[:4] == b"OggS",
    }.get(ext, False)


async def bounded_form(request):
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        error(415, "unsupported_media_type", "Use multipart/form-data.")
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_BODY_BYTES:
        error(413, "upload_too_large", "Upload exceeds the size limit.")

    class BodyTooLarge(MultiPartException):
        pass

    async def bounded_stream():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_BODY_BYTES:
                # The parser closes its spooled files when this exception is raised.
                raise BodyTooLarge("Upload exceeds the size limit.")
            yield chunk

    try:
        return await MultiPartParser(
            request.headers, bounded_stream(), max_files=2, max_fields=3
        ).parse()
    except BodyTooLarge:
        error(413, "upload_too_large", "Upload exceeds the size limit.")
    except MultiPartException:
        error(400, "multipart_invalid", "Invalid multipart upload.")
