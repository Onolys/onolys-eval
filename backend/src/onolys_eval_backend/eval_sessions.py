"""Import immutable eval inputs with content-addressed transcript and gold blobs."""

import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from onolys_api.data.blobs import BlobNotFoundError
from onolys_api.data.models import Doc
from onolys_api.transcription.transcript import (
    inferred_clinician_speaker,
    session_language,
    validate_transcript_input,
)
from onolys_engine import CodedSpan, Engine, Transcript
from onolys_eval.constants import DEFAULT_EVALUATION
from onolys_eval.gold import Gold
from pydantic import BaseModel

from onolys_eval_backend.constants import GOLD_PREFIX, TRANSCRIPT_PREFIX
from onolys_eval_backend.storage import read_json


class SessionImportError(ValueError):
    """An input problem with a message safe to show."""


def canonical_bytes(obj) -> bytes:
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def canonical_sha256(obj) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


class BlobRef(BaseModel):
    sha256: str
    path: str


class EvalSession(Doc):
    sid: str
    input_sha256: str
    transcript_ref: BlobRef
    gold_ref: BlobRef | None = None
    dataset_id: str | None = None
    dataset_session_id: str
    source: Literal["dataset", "upload"]
    title: str | None = None
    change_goal: str | None = None
    coded_span: CodedSpan | None = None
    language: str
    clinician_speaker: str


@dataclass(frozen=True)
class SessionSource:
    dataset_id: str | None
    dataset_session_id: str
    source: str
    title: str | None
    transcript_path: str
    gold_path: str | None
    change_goal: str | None
    coded_span: dict | None
    language: str | None = None


def _pin(blobs, prefix: str, payload: dict) -> BlobRef:
    digest = canonical_sha256(payload)
    ref = BlobRef(sha256=digest, path=f"{prefix}/{digest}.json")
    data = canonical_bytes(payload)
    if not blobs.exists(ref.path) or blobs.get_bytes(ref.path) != data:
        blobs.put_bytes(ref.path, data, "application/json")
    return ref


def read_transcript(blobs, session: EvalSession) -> Transcript:
    """Read and verify the exact input pinned when the session was imported."""
    data = json.loads(blobs.get_bytes(session.transcript_ref.path))
    if canonical_sha256(data) != session.transcript_ref.sha256:
        raise SessionImportError("Pinned transcript changed")
    return Transcript.model_validate(data)


def ensure_session(services, source: SessionSource) -> str:
    reader = services.datasets if source.source == "dataset" else services.audio_bucket
    transcript = validate_transcript_input(read_json(reader, source.transcript_path))
    clinician = inferred_clinician_speaker(transcript)
    if clinician is None or not any(t.role == "client" for t in transcript.turns):
        raise SessionImportError("Unresolved speakers")
    span = CodedSpan.model_validate(source.coded_span) if source.coded_span else None
    Engine.load(DEFAULT_EVALUATION).check_input(transcript, span)
    gold_ref = None
    if source.gold_path:
        try:
            gold = Gold.model_validate(read_json(reader, source.gold_path))
        except BlobNotFoundError:
            gold = None
        if gold is not None:
            if source.dataset_id and (
                gold.dataset_id != source.dataset_id
                or gold.session_id != source.dataset_session_id
            ):
                raise SessionImportError("Gold identity mismatch")
            if any(row.turn_id not in {t.id for t in transcript.turns}
                   for row in gold.utterance_codes or []):
                raise SessionImportError("Gold refers to an unknown transcript turn")
            Engine.load(DEFAULT_EVALUATION).check_input(
                transcript, CodedSpan.model_validate(gold.coded_span.model_dump())
            )
            gold_ref = _pin(
                services.blobs, GOLD_PREFIX, gold.model_dump(mode="json", by_alias=True)
            )
    transcript_ref = _pin(services.blobs, TRANSCRIPT_PREFIX, transcript.model_dump(mode="json"))
    inputs = {
        "dataset_id": source.dataset_id,
        "dataset_session_id": source.dataset_session_id,
        "source": source.source,
        "transcript_ref": transcript_ref.model_dump(),
        "gold_ref": gold_ref.model_dump() if gold_ref else None,
        "change_goal": source.change_goal,
        "coded_span": span.model_dump() if span else None,
        "language": session_language(source.language or "auto", transcript.language),
        "clinician_speaker": clinician,
    }
    fingerprint = canonical_sha256(inputs)
    session = EvalSession(
        sid=fingerprint[:32], input_sha256=fingerprint, title=source.title, **inputs
    )
    services.repository.create_session(session)
    return session.sid
