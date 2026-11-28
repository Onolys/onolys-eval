"""Build tiny synthetic raw caches and read converter output back (no dataset text)."""
import json
from pathlib import Path

from onolys_eval.manifest import DatasetManifest

RETRIEVED = "2026-11-24T00:00:00+00:00"


def provenance(raw: Path, dataset_id: str, files: dict[str, tuple[str, str]]) -> None:
    """Write raw/fetch.json; ``files`` maps file name to (url, sha256)."""
    (raw / "fetch.json").write_text(json.dumps({"dataset_id": dataset_id, "files": {
        name: {"url": url, "sha256": sha, "retrieved_at": RETRIEVED}
        for name, (url, sha) in files.items()}}))


def raw_dir(cache: Path, dataset_id: str) -> Path:
    raw = cache / dataset_id / "raw"
    raw.mkdir(parents=True)
    return raw


def session(session_id, labels, **extra) -> dict:
    return {"session_id": session_id, "title": f"Synthetic {session_id}", "clinician_labels": labels,
            "code_header": None, "change_goal": "x", "change_goal_source": "curated",
            "coded_span": None, "notes": "", **extra}


def manifest(dataset_id, source_format, source_files, sessions, **extra) -> DatasetManifest:
    return DatasetManifest.model_validate({
        "dataset_id": dataset_id, "title": "t", "license_note": "l",
        "source_page": "https://example.org", "miti_version": None,
        "source_media": ["video", "transcript"], "source_format": source_format,
        "source_files": source_files, "sessions": sessions, **extra})


def written(cache: Path, dataset_id: str, session_id: str) -> tuple[dict, dict]:
    """The transcript and gold JSON a conversion wrote for one session."""
    folder = cache / dataset_id / session_id
    return (json.loads((folder / "transcript.json").read_text()),
            json.loads((folder / "gold.json").read_text()))
