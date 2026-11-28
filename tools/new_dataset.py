"""Write ``datasets/<id>/manifest.yaml`` for a dataset from its converter's ``session_specs``.

The header (title, licence, source files, ...) lives only in ``manifest.yaml``: pass it once
as ``--header header.yaml`` (every manifest field except ``sessions``), or omit ``--header`` to
refresh the sessions of an existing manifest. The converter subclass must already be registered
(``onolys_eval/convert/<dataset>.py``) and define ``session_specs``. A session whose text
exceeds the engine's 6,000-word coded cap gets a ``coded_span`` that stops before the cap.

    uv run python tools/new_dataset.py <dataset_id> --header header.yaml [--cache DIR]
"""
import argparse
from pathlib import Path

import yaml
from onolys_eval.convert import converter_class
from onolys_eval.convert.base import DATASETS_DIR
from onolys_eval.fetch import fetch_dataset
from onolys_eval.manifest import DatasetManifest, SessionManifest

MAX_WORDS = 6000


def _capped(converter, source, session: SessionManifest) -> SessionManifest:
    """The session with a ``coded_span`` limiting its coded text to ``MAX_WORDS``."""
    if session.coded_span is not None:
        return session
    words = 0
    for index, turn in enumerate(converter.turns(source, session)):
        words += len(turn["text"].split())
        if words > MAX_WORDS:
            data = session.model_dump()
            data["coded_span"] = {"start_turn": 0, "end_turn": index}
            data["notes"] += f"; coded_span limits the coded text to the {MAX_WORDS}-word engine cap"
            return SessionManifest.model_validate(data)
    return session


def _yaml_data(manifest: DatasetManifest) -> dict:
    """Manifest as committed YAML data: empty optional fields left out."""
    data = manifest.model_dump(mode="json")
    for key in ("label_scheme", "transcript_origin", "labels_summary"):
        if data[key] is None:
            del data[key]
    if data["language"] == "en":
        del data["language"]
    for key in ("overlaps_with", "source_files"):
        if not data[key]:
            del data[key]
    for session in data["sessions"]:
        for key in ("pdf_layout", "uncoded_pdf_layout"):
            del session[key]
        for key in ("uncoded_url", "coded_url", "audio_url", "source_media"):
            if session[key] is None:
                del session[key]
    return data


def new_dataset(dataset_id: str, header_file: Path | None = None, *,
                datasets_dir: Path = DATASETS_DIR, cache: Path | None = None) -> DatasetManifest:
    """Fetch the dataset's source files, derive its sessions and write its manifest."""
    path = datasets_dir / dataset_id / "manifest.yaml"
    if header_file is None and not path.exists():
        raise SystemExit(f"{path} does not exist: pass --header with the dataset header")
    header = yaml.safe_load((header_file or path).read_text())
    for key in ("sessions", "sessions_from_source"):
        header.pop(key, None)
    header.setdefault("dataset_id", dataset_id)
    # A header-only manifest that derives its sessions at convert time: fetch, read, list.
    stub = DatasetManifest.model_validate({**header, "sessions_from_source": True})
    raw = fetch_dataset(stub, cache)
    converter = converter_class(stub)(datasets_dir)
    listed = converter.resolve_sessions(stub, cache).sessions
    source = converter.read(raw)
    sessions = [_capped(converter, source, session) for session in listed]
    manifest = DatasetManifest.model_validate(
        {**header, "sessions": [s.model_dump() for s in sessions]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(_yaml_data(manifest), sort_keys=False, allow_unicode=True,
                                   width=10_000))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dataset", help="Dataset identifier")
    parser.add_argument("--header", type=Path, help="YAML with the manifest fields except sessions")
    parser.add_argument("--cache", type=Path, help="Cache directory (outside git)")
    args = parser.parse_args()
    result = new_dataset(args.dataset, args.header, cache=args.cache)
    print(f"wrote datasets/{args.dataset}/manifest.yaml: {len(result.sessions)} sessions")
