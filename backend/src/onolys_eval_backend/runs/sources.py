"""Session sources for a run: dataset manifest, saved upload, or pinned rerun."""

from fastapi import HTTPException
from onolys_api.data.blobs import BlobNotFoundError

from onolys_eval_backend.catalog import read_dataset
from onolys_eval_backend.eval_sessions import (
    SessionImportError,
    SessionSource,
    read_transcript,
)
from onolys_eval_backend.runs.models import SavedInputUnavailable


def dataset_sources(services, body, engines):
    ref = body.input
    manifest = read_dataset(services.datasets, ref.dataset_id)
    sessions = {s.session_id: s for s in manifest.sessions}
    if any(sid not in sessions for sid in ref.session_ids):
        raise ValueError("Unknown dataset session")
    sources = []
    for sid in ref.session_ids:
        session = sessions[sid]
        base = f"datasets/{ref.dataset_id}/{sid}"
        has_gold = f"{base}/gold.json" in services.datasets.list(f"{base}/gold.json")
        sources.append(
            (
                SessionSource(
                    dataset_id=ref.dataset_id,
                    dataset_session_id=sid,
                    source="dataset",
                    title=session.title,
                    transcript_path=f"{base}/transcript.json",
                    gold_path=f"{base}/gold.json" if has_gold else None,
                    change_goal=session.change_goal,
                    coded_span=session.coded_span.model_dump() if session.coded_span else None,
                    language=body.language,
                ),
                has_gold,
            )
        )
    return sources


def upload_sources(services, body):
    ref = body.input
    upload = services.repository.get_upload(ref.upload_id)
    if upload is None:
        raise HTTPException(404, "Upload not found.")
    if upload.get("status") != "ready":
        raise HTTPException(409, "Upload is not ready.")
    has_gold = upload.get("has_gold") is True and bool(upload.get("gold_path"))
    return [
        (
            SessionSource(
                dataset_id=None,
                dataset_session_id=ref.upload_id,
                source="upload",
                title=upload.get("title") or ref.upload_id,
                transcript_path=upload["transcript_path"],
                gold_path=upload["gold_path"] if has_gold else None,
                change_goal=body.change_goal or upload.get("change_goal"),
                coded_span=body.coded_span
                if body.coded_span is not None
                else upload.get("coded_span"),
                language=body.language or upload.get("language"),
            ),
            has_gold,
        )
    ]


def pinned_sessions(services, body, pinned):
    """Rerun: reuse the saved sids if each still exists with the same transcript hash."""
    ref = body.input
    entries = sorted(pinned.items(), key=lambda item: item[1]["order"])
    expected = ref.session_ids if ref.dataset_id else [ref.upload_id]
    if [entry["dataset_session_id"] for _, entry in entries] != expected:
        raise ValueError("Saved input sessions do not match input reference")
    gone = "A saved input session is no longer available. Create a new run."
    out = []
    for sid, entry in entries:
        session = services.repository.get_session(sid)
        if session is None:
            raise SavedInputUnavailable(gone)
        try:
            read_transcript(services.blobs, session)
        except (BlobNotFoundError, SessionImportError):
            raise SavedInputUnavailable(gone) from None
        sha = session.transcript_ref.sha256
        if sha != entry.get("transcript_sha256"):
            raise SavedInputUnavailable(
                "A saved input transcript has changed. Create a new run."
            )
        out.append((sid, entry["dataset_session_id"], sha, session.gold_ref))
    return out
