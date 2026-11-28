"""Converter base class: everything common to datasets lives here.

A dataset is a small subclass (how to read its raw files, which sessions and turns they
hold) plus ``datasets/<id>/mapping.yaml`` (speaker roles, label-to-code maps, labeled ids).
The base owns provenance, turn spans, partial counts, gold building, writing and status.
Subclasses register themselves in ``CONVERTERS`` under their ``source_format``.

Override ``read``, ``turns`` and, for datasets whose sessions are derived from the source
file, ``session_specs``. ``counts``, ``globals`` and ``quality`` have defaults: tally the
turn codes, no globals, no quality label. ``warn`` records a gold warning (the conversion
then exits non-zero); ``note`` adds an informational report line.
"""
import csv
import html
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path
from typing import ClassVar, Literal
from urllib.parse import unquote

import yaml

from .._contracts import Contract, HttpURL, Nonempty, TimeSpan
from ..fetch import default_cache, require_external_path
from ..gold import COUNT_IDS, CountId, Gold
from ..manifest import DatasetManifest, SessionManifest

DATASETS_DIR = Path(__file__).resolve().parents[4] / "datasets"
CONVERTERS: dict[str, type["Converter"]] = {}


class Mapping(Contract):
    """Dataset tables from ``datasets/<id>/mapping.yaml``; every field is optional."""
    # Raw speaker value -> role, e.g. {"therapist": "clinician", "client": "client"}.
    roles: dict[str, Literal["clinician", "client"]] = {}
    # Raw label -> count id, and labels that are known but deliberately not counted.
    labels: dict[str, CountId] = {}
    ignored_labels: list[str] = []
    # Count ids the dataset labels (integers, 0 when absent); the rest are null.
    # Omitted = every count is labeled; [] = none is.
    labeled: list[CountId] | None = None
    source_urls: list[HttpURL] = []
    label_scheme: Nonempty | None = None
    label_source: Nonempty | None = None


def load_mapping(dataset_id: str, datasets_dir: Path = DATASETS_DIR) -> Mapping:
    path = datasets_dir / dataset_id / "mapping.yaml"
    if not path.exists():
        return Mapping()
    return Mapping.model_validate(yaml.safe_load(path.read_text()) or {})


class Converter:
    dataset_id: ClassVar[str | None] = None   # None: the class serves several datasets
    source_format: ClassVar[str]

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__bases__ != (Converter,):
            raise TypeError(f"{cls.__name__}: subclass Converter directly, one level only")
        source_format = cls.__dict__.get("source_format")
        if not source_format:
            raise TypeError(f"{cls.__name__} must set source_format")
        if source_format in CONVERTERS:
            raise ValueError(f"Duplicate source_format {source_format!r}: "
                             f"{CONVERTERS[source_format].__name__} already registered")
        CONVERTERS[source_format] = cls

    def __init__(self, datasets_dir: Path = DATASETS_DIR):
        self.datasets_dir = datasets_dir
        self.warnings: list[str] = []
        self.notes: list[str] = []

    # --- override in subclasses -------------------------------------------------------
    def read(self, raw: Path):
        """Parse the fetched raw files into whatever ``source`` the other methods use."""
        raise NotImplementedError

    def session_specs(self, source) -> list[dict]:
        """Session manifest rows derived from the source (``sessions_from_source`` only)."""
        raise NotImplementedError

    def turns(self, source, session: SessionManifest) -> list[dict]:
        """Ordered turns: ``make_turn`` dicts; ``codes`` when the dataset is coded."""
        raise NotImplementedError

    def counts(self, turns: list[dict], session: SessionManifest) -> dict:
        """Counts for the turns inside the coded span; default tallies their codes."""
        return self.partial_counts(Counter(c for t in turns for c in t.get("codes", [])))

    def globals(self, source, session: SessionManifest) -> dict | None:
        return None

    def quality(self, source, session: SessionManifest) -> str | None:
        return None

    def source_name(self, source, session: SessionManifest) -> str:
        """Raw file (key in fetch.json) the session comes from; default the first source file."""
        return unquote(self.manifest.source_files[0].rstrip("/").rsplit("/", 1)[-1])

    def label_source(self, source, session: SessionManifest) -> str | None:
        """Who labeled the session; default the mapping's value."""
        return self.mapping.label_source

    def finish(self, source) -> list[str]:
        """Report lines appended after the session summary line."""
        return []

    # --- helpers for subclasses ------------------------------------------------------
    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def note(self, message: str) -> None:
        self.notes.append(message)

    def make_turn(self, number: int, speaker: str, text: str, *, role: str | None = None,
                  codes: list[str] | None = None) -> dict:
        if role is None:
            if speaker not in self.mapping.roles:
                raise ValueError(f"Unknown speaker: {speaker!r}")
            role = self.mapping.roles[speaker]
        turn = {"id": f"t{number}", "speaker": speaker, "role": role, "text": text}
        return turn if codes is None else {**turn, "codes": codes}

    def partial_counts(self, counter: Counter) -> dict:
        """Integers for labeled ids (0 when absent), null (not labeled) for the rest."""
        labeled = COUNT_IDS if self.mapping.labeled is None else self.mapping.labeled
        return {key: (int(counter[key]) if key in labeled else None) for key in COUNT_IDS}

    @staticmethod
    def parse_csv(text: str, *, delimiter: str = ",") -> list[dict]:
        return list(csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter))

    @classmethod
    def read_csv(cls, path: Path, *, delimiter: str = ",", encoding: str = "utf-8") -> list[dict]:
        return cls.parse_csv(path.read_text(encoding=encoding), delimiter=delimiter)

    @staticmethod
    def read_zip(path: Path) -> dict[str, bytes]:
        """Member name to bytes for every file in the archive."""
        with zipfile.ZipFile(path) as archive:
            return {n: archive.read(n) for n in archive.namelist() if not n.endswith("/")}

    @staticmethod
    def read_json(path: Path):
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def read_html(path: Path) -> str:
        return path.read_text(encoding="utf-8")

    @staticmethod
    def html_text(fragment: str) -> str:
        """Plain text of an HTML fragment: tags dropped, entities decoded, spaces collapsed."""
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())

    # --- owned by the base -----------------------------------------------------------
    def _open(self, manifest: DatasetManifest) -> None:
        if self.dataset_id is not None and manifest.dataset_id != self.dataset_id:
            raise ValueError(f"{type(self).__name__} converts {self.dataset_id}, "
                             f"not {manifest.dataset_id}")
        self.manifest = manifest
        self.mapping = load_mapping(manifest.dataset_id, self.datasets_dir)
        self.warnings, self.notes = [], []

    def _read_source(self, raw: Path):
        try:
            return self.read(raw)
        except FileNotFoundError as error:
            raise ValueError(f"Missing source file {error.filename}; run fetch first") from error

    def _with_sessions(self, manifest: DatasetManifest, source) -> DatasetManifest:
        if not manifest.sessions_from_source:
            return manifest
        sessions = [SessionManifest.model_validate(s) for s in self.session_specs(source)]
        return manifest.model_copy(update={"sessions": sessions, "sessions_from_source": False})

    def resolve_sessions(self, manifest: DatasetManifest, cache: Path | None = None):
        """The manifest with its session list, derived from the cached source if declared."""
        self._open(manifest)
        if not manifest.sessions_from_source:
            return manifest
        cache = require_external_path(cache if cache is not None else default_cache())
        return self._with_sessions(manifest, self._read_source(cache / manifest.dataset_id / "raw"))

    @staticmethod
    def span_bounds(session: SessionManifest, turn_count: int) -> tuple[int, int]:
        span = session.coded_span
        if span is None:
            return 0, turn_count
        if isinstance(span, TimeSpan):
            raise ValueError(f"{session.session_id}: time spans are not supported for text corpora")
        if not 0 <= span.start_turn < span.end_turn <= turn_count:
            raise ValueError(f"{session.session_id}: coded_span outside the transcript")
        return span.start_turn, span.end_turn

    def make_gold(self, session: SessionManifest, source_record: dict, *, counts: dict,
                  utterance_codes, globals_, quality, label_source, coded_span) -> Gold:
        return Gold.model_validate({
            "schema": "gold.v1", "dataset_id": self.manifest.dataset_id,
            "session_id": session.session_id, "source": source_record, "coded_span": coded_span,
            "counts": counts, "globals": globals_, "utterance_codes": utterance_codes,
            "parse": {"method": "auto", "warnings": self.warnings},
            "quality_label": quality, "label_source": label_source,
            "label_scheme": self.mapping.label_scheme or self.manifest.label_scheme})

    def build(self, source, session: SessionManifest, files: dict):
        """Return (transcript, gold or None). Invalid globals give no gold, never a guess."""
        turns = self.turns(source, session)
        start, end = self.span_bounds(session, len(turns))
        covered = turns[start:end]
        counts = self.counts(covered, session)
        globals_ = self.globals(source, session)
        for key, value in (globals_ or {}).items():
            if not isinstance(value, int) or not 1 <= value <= 5:
                self.warn(f"globals-out-of-range: {key}={value}")
        transcript = {"language": self.manifest.language, "turns": [
            {k: v for k, v in t.items() if k != "codes"} for t in turns]}
        if any(w.startswith("globals-out-of-range:") for w in self.warnings):
            return transcript, None
        record = files[self.source_name(source, session)]
        gold = self.make_gold(
            session, {"coded_url": record["url"], "retrieved_at": record["retrieved_at"],
                      "sha256": record["sha256"]},
            counts=counts, globals_=globals_, quality=self.quality(source, session),
            label_source=self.label_source(source, session),
            utterance_codes=([{"turn_id": t["id"], "codes": t["codes"]} for t in covered]
                             if any("codes" in t for t in turns) else None),
            coded_span=({"start_turn": start, "end_turn": end} if session.coded_span else None))
        return transcript, gold

    def write_outputs(self, root: Path, session: SessionManifest, transcript: dict,
                      gold: Gold | None) -> None:
        """Write transcript.json and gold.json; without gold, remove stale outputs instead."""
        target = require_external_path(root / session.session_id)
        if gold is None:
            for filename in ("transcript.json", "gold.json"):
                require_external_path(target / filename).unlink(missing_ok=True)
            return
        target.mkdir(parents=True, exist_ok=True)
        for filename, data in (("transcript.json", transcript),
                               ("gold.json", gold.model_dump(mode="json", by_alias=True))):
            require_external_path(target / filename).write_text(json.dumps(data, indent=2) + "\n")

    def convert_session(self, root: Path, session: SessionManifest, source,
                        files: dict) -> tuple[int, list[str]]:
        """Convert and write one session; return (status, report lines)."""
        self.warnings = []
        transcript, gold = self.build(source, session, files)
        lines = [f"{session.session_id}: {w}" for w in self.warnings]
        self.write_outputs(root, session, transcript, gold)
        return int(gold is None or bool(self.warnings)), lines

    def summary(self, sessions: list[SessionManifest]) -> list[str]:
        """Report lines that close the per-session lines."""
        return [f"{len(sessions)} sessions processed"]

    def convert(self, manifest: DatasetManifest, cache: Path | None = None,
                session_id: str | None = None) -> tuple[int, list[str]]:
        """Write transcript.json and gold.json per session; return (status, report lines)."""
        self._open(manifest)
        cache = require_external_path(cache if cache is not None else default_cache())
        root = cache / manifest.dataset_id
        provenance = json.loads((root / "raw" / "fetch.json").read_text())
        if provenance["dataset_id"] != manifest.dataset_id:
            raise ValueError("fetch.json dataset_id does not match manifest")
        source = self._read_source(root / "raw")
        sessions = [s for s in self._with_sessions(manifest, source).sessions
                    if session_id in (None, s.session_id)]
        if not sessions:
            raise ValueError(f"Unknown session: {session_id}")
        status, report = 0, []
        for session in sessions:
            code, lines = self.convert_session(root, session, source, provenance["files"])
            status, report = max(status, code), report + lines
        return status, self.notes + report + self.summary(sessions) + self.finish(source)
