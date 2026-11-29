"""Load one eval group into a bounded, hash-checked projection."""
from dataclasses import dataclass
from typing import Any

from onolys_eval.metrics.operations import (
    final_attempts,
)
from onolys_eval.summary.gold_view import GoldProjection, project_gold
from onolys_eval.summary.run_report import ParsedRun, parse_report
from onolys_eval.summary.source import EvalRunSource, SourceNotFound
from onolys_eval.summary.transcript_view import TranscriptChanged, TurnView, project_transcript

from onolys_eval_backend.compare.cache import CompareCache
from onolys_eval_backend.compare.errors import GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.constants import MAX_COMPARE_ATTEMPTS, MAX_UNITS
from onolys_eval_backend.costs import CostEstimate, PriceBook, estimate_route_cost
from onolys_eval_backend.eval_sessions import canonical_sha256


@dataclass(frozen=True)
class LoadedSession:
    gold: GoldProjection
    turns: tuple[TurnView, ...]
    transcript_changed: bool = False

    def require_turns(self) -> tuple[TurnView, ...]:
        if self.transcript_changed:
            raise TranscriptChanged("transcript_changed")
        return self.turns


@dataclass(frozen=True)
class LoadedRun:
    cell: dict[str, Any]
    doc: dict[str, Any]
    parsed: ParsedRun
    turns: tuple[TurnView, ...]
    cost: CostEstimate


@dataclass(frozen=True)
class CompareProjection:
    group: dict[str, Any]
    sessions: dict[str, LoadedSession]
    runs: tuple[LoadedRun, ...]  # final done attempts only, including unparseable
    attempts: tuple[dict[str, Any], ...]  # all cells for time, cost, failures and exclusions


class CompareLoader:
    def __init__(self, source: EvalRunSource, prices: PriceBook,
                 cache: CompareCache | None = None, max_runs: int = MAX_UNITS,
                 max_attempts: int = MAX_COMPARE_ATTEMPTS):
        self.source, self.prices = source, prices
        self.cache = cache if cache is not None else CompareCache()
        self.max_runs, self.max_attempts = max_runs, max_attempts

    def load(self, eval_run_id: str) -> CompareProjection:
        group = self.source.eval_run(eval_run_id)
        cells = self.source.cells(eval_run_id)
        final = final_attempts(cells)
        if len(final) > self.max_runs or len(cells) > self.max_attempts \
                or len(group["sessions"]) > self.max_runs:
            raise ReadLimitExceeded(eval_run_id)
        cached = self.cache.get(eval_run_id, cells, group["status"])
        if cached is not None:
            return cached
        entries = {s["session_id"]: s for s in group["sessions"]}
        if any(c["sid"] not in entries for c in cells):
            raise SourceNotFound("cell outside eval run")
        sessions, transcripts, golds = {}, {}, {}
        for sid, entry in entries.items():
            sha = entry.get("gold_sha256")
            if sha and sha not in golds:
                gold = self.source.gold(sha)
                if canonical_sha256(gold) != sha:
                    raise GoldHashMismatch(sha)
                golds[sha] = project_gold(gold)
            human = golds[sha] if sha else GoldProjection(None, {}, {}, None, None)
            sessions[sid] = LoadedSession(human, ())
        runs = []
        for cell in final:
            if cell["status"] != "done" or not cell.get("run_id"):
                continue
            sid, rid = cell["sid"], cell["run_id"]
            doc = self.source.run_doc(sid, rid)
            engine = doc["engine"]
            try:
                report = self.source.report(sid, rid)
            except SourceNotFound:
                report = {}
            parsed = parse_report(engine, report)
            if sid not in transcripts:
                transcripts[sid] = self.source.transcript(sid)
            try:
                turns = project_transcript(doc, transcripts[sid])
            except TranscriptChanged:
                turns = ()
                sessions[sid] = LoadedSession(sessions[sid].gold, (), True)
            else:
                if not sessions[sid].transcript_changed:
                    sessions[sid] = LoadedSession(sessions[sid].gold, turns)
            runs.append(LoadedRun(dict(cell), doc, parsed, turns,
                                  estimate_route_cost(self.prices, doc)))
        projection = CompareProjection(group, sessions, tuple(runs), tuple(dict(c) for c in cells))
        self.cache.put(eval_run_id, cells, group["status"], projection)
        return projection

    def session_turns(self, projection: CompareProjection, sid: str) -> tuple[TurnView, ...]:
        """Reverify saved transcripts on line reads, including after a terminal cache hit."""
        entry = next((s for s in projection.group["sessions"] if s["session_id"] == sid), None)
        if entry is None:
            raise SourceNotFound(sid)
        mine = [r for r in projection.runs if r.cell["sid"] == sid]
        if not mine:
            return ()
        transcript = self.source.transcript(sid)
        turns = ()
        for run in mine:
            turns = project_transcript(run.doc, transcript)
        return turns
