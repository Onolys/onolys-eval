"""Read one eval group into bounded, hash-checked compare projections. No writes or providers."""
import json
import re
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from onolys_eval.metrics.agreement import NOT_LABELED, SessionInput, compute_metrics
from onolys_eval.metrics.lines import LineSession, line_result
from onolys_eval.metrics.operations import (
    cost_cell,
    coverage,
    excluded,
    final_attempts,
    gate,
    mark_skipped,
    operational,
    skipped_combo_keys,
    split_parsed,
)
from onolys_eval.summary.gold_view import GoldProjection, project_gold
from onolys_eval.summary.run_report import ParsedRun, parse_report
from onolys_eval.summary.source import EvalRunSource, SourceNotFound
from onolys_eval.summary.transcript_view import TranscriptChanged, TurnView, project_transcript

from onolys_eval_backend import eval_view
from onolys_eval_backend.compare_cache import CompareCache
from onolys_eval_backend.costs import CostEstimate, PriceBook, estimate_route_cost
from onolys_eval_backend.eval_sessions import canonical_sha256
from onolys_eval_backend.scheduler.plan import plan_cells


class GoldHashMismatch(ValueError):
    """Stored gold does not match the group's pinned content hash."""


class ReadLimitExceeded(ValueError):
    """The group exceeds the configured bounded compare input size."""


class ServiceEvalRunSource:
    """Eval-run read adapter; a fresh instance per request keeps its group snapshot isolated."""
    def __init__(self, services, max_runs: int = 499, max_attempts: int = 4990):
        self.services = services
        self.max_runs, self.max_attempts = max_runs, max_attempts
        self._groups: dict[str, dict] = {}
        self._cells: dict[str, list[dict]] = {}

    def eval_run(self, eval_run_id: str) -> dict[str, Any]:
        services = self.services
        doc = services.repository.get_run(eval_run_id)
        if not doc:
            raise SourceNotFound(eval_run_id)
        sessions_raw = doc.get("sessions") or {}
        planned = (len(sessions_raw) * len(doc.get("combos") or [])
                   * sum(e != "human" for e in doc.get("engines") or []) * doc["repeats"])
        attempts = sum(len(s.get("runs") or []) for s in sessions_raw.values())
        if planned > self.max_runs or attempts > self.max_attempts:
            raise ReadLimitExceeded(eval_run_id)
        self._groups[eval_run_id] = doc
        self._cells.pop(eval_run_id, None)
        cells = self.cells(eval_run_id)
        sessions = []
        for sid, entry in sorted((doc.get("sessions") or {}).items(),
                                 key=lambda kv: kv[1].get("order", 0)):
            ref = next((c.get("gold_ref") for c in cells if c["sid"] == sid), None)
            sessions.append({"session_id": sid,
                             "dataset_session_id": entry.get("dataset_session_id"),
                             "gold_sha256": ref.get("sha256") if ref else None,
                             "transcript_sha256": entry.get("transcript_sha256")})
        combos = {}
        resolved = (doc.get("saved_config") or {}).get("resolved_combos") or {}
        for cell in plan_cells(doc):
            ck = f"{cell['engine']}|{cell['combo_key']}"
            route = resolved[cell["combo_key"]]["route"]
            model = route.get("litellm_id", "")
            combos[ck] = {**cell["combo"], "combo_key": ck, "engine": cell["engine"],
                          "litellm_id": model, "provider": model.split("/")[0]}
        return {"eval_run_id": eval_run_id, "name": doc.get("name"),
                "dataset_id": (doc.get("input") or {}).get("dataset_id"),
                "status": doc["status"],
                "cancelled_at": doc.get("cancelled_at"), "sessions": sessions,
                "progress": {key: doc.get(key) or 0
                             for key in ("done_units", "total_units", "skipped_units")},
                "combos": list(combos.values()), "repeats": doc["repeats"],
                "runs": [{**c, "session_id": c["sid"]} for c in cells]}

    def cells(self, eval_run_id: str) -> list[dict[str, Any]]:
        if eval_run_id not in self._groups:
            self.eval_run(eval_run_id)
        if eval_run_id not in self._cells:
            self._cells[eval_run_id] = [
                {**c, "combo_key": f"{c['engine']}|{c['combo_key']}"} if c.get("engine") else c
                for c in eval_view.list_cells(
                    self.services, eval_run_id, self._groups[eval_run_id])]
        return self._cells[eval_run_id]

    def _session(self, sid):
        session = self.services.repository.get_session(sid)
        if session is None:
            raise SourceNotFound(sid)
        return session

    def run_doc(self, sid: str, run_id: str) -> dict[str, Any]:
        cell = self.services.repository.get_cell(run_id)
        if cell is None or cell.sid != sid or cell.eval_run_id not in self._groups:
            raise SourceNotFound(run_id)
        session = self._session(sid)
        return {
            **cell.model_dump(mode="json"),
            "transcript_sha256": self._groups[cell.eval_run_id]["sessions"][sid][
                "transcript_sha256"],
            "coded_span": session.coded_span.model_dump() if session.coded_span else None,
            "clinician_speaker": session.clinician_speaker,
        }

    def report(self, sid: str, run_id: str) -> dict[str, Any]:
        self.run_doc(sid, run_id)
        report = self.services.repository.get_report(run_id)
        if report is None:
            raise SourceNotFound(run_id)
        return {"report": report}

    def transcript(self, sid: str) -> dict[str, Any]:
        session = self._session(sid)
        try:
            data = json.loads(self.services.blobs.get_bytes(session.transcript_ref.path))
        except FileNotFoundError as exc:
            raise SourceNotFound(sid) from exc
        return {"sha256": canonical_sha256(data), "transcript": data}

    def gold(self, sha256: str) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise GoldHashMismatch(sha256)
        try:
            return json.loads(self.services.blobs.get_bytes(f"gold/{sha256}.json"))
        except FileNotFoundError as exc:
            raise SourceNotFound(sha256) from exc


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
                 cache: CompareCache | None = None, max_runs: int = 499,
                 max_attempts: int = 4990):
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


NO_LINE_LABELS = "no human line labels"


class CompareError(Exception):
    """A compare read that cannot be served; `status` and `code` map to the HTTP error."""
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


@dataclass
class CompareData:
    """Everything the metrics read for one eval run and one combo selection."""
    loader: CompareLoader
    projection: CompareProjection
    combos: list
    keys: list
    skipped: set
    sessions: list
    line_sessions: list
    metrics: Any
    ops: dict
    common: dict

    @cached_property
    def line_result(self):
        """Line metrics of the paired cohort, computed once for all line metrics."""
        return line_result(self)

    def unmet(self, need: str) -> str | None:
        """The n/a reason when a metric's `need` is not met by this data, else None."""
        humans = [s.human for s in self.sessions]
        if need == "human_counts":
            ok = any(h.counts for h in humans)
        elif need == "human_globals":
            ok = any(h.globals for h in humans)
        elif need == "human_lines":
            ok = any(h.utterance_codes is not None for h in humans)
        else:
            raise ValueError(f"unknown need {need!r}")
        return None if ok else NO_LINE_LABELS if need == "human_lines" else NOT_LABELED


def load_compare_data(loader: CompareLoader, prices: PriceBook, eval_run_id: str,
                      combos: str | None) -> CompareData:
    """The one loader: read the run, pick combos, and compute session metrics and operations."""
    try:
        projection = loader.load(eval_run_id)
    except SourceNotFound:
        raise CompareError(404, "not_found") from None
    except GoldHashMismatch:
        raise CompareError(409, "gold_changed") from None
    except ReadLimitExceeded:
        raise CompareError(409, "compare_limit_exceeded") from None
    group = projection.group
    code = gate(group, projection.attempts)
    if code:
        raise CompareError(409, code)
    available = {c["combo_key"]: c for c in group["combos"]}
    keys = list(dict.fromkeys(combos.split(","))) if combos else list(available)
    if not keys or any(k not in available for k in keys):
        raise CompareError(422, "invalid_combos")
    selected = [available[k] for k in keys]
    pairs = [(r.cell, r.parsed) for r in projection.runs]
    runs, bad = split_parsed(pairs)
    sessions = [SessionInput(sid, s.gold, runs.get(sid, {}))
                for sid, s in projection.sessions.items()]
    line_sessions = [LineSession(sid, s.gold, s.turns, runs.get(sid, {}))
                     for sid, s in projection.sessions.items() if not s.transcript_changed]
    skipped = skipped_combo_keys(group) & set(keys)
    active = [k for k in keys if k not in skipped]
    metrics = mark_skipped(compute_metrics(sessions, active or keys), skipped)
    # Operational metadata comes from saved RunDocs for completed runs, including their
    # pinned route cost. Failed cells retain the eval run's saved usage/error metadata.
    docs = {r.cell["run_id"]: r.doc for r in projection.runs}
    attempts = []
    for original in projection.attempts:
        cell = dict(original)
        doc = docs.get(cell.get("run_id"), {})
        for field in ("started", "ended", "error"):
            if doc.get(field) is not None:
                cell[field] = doc[field]
        if "usage" in doc:
            cell["run_info"] = {**doc.get("run_info", {}), "usage": doc["usage"]}
        attempts.append(cell)
    ops = operational(attempts, selected, prices, bad)
    for combo in selected:
        key = combo["combo_key"]
        mine = [r for r in projection.runs if r.cell["combo_key"] == key
                and r.doc.get("usage") is not None]
        costs = [r.cost.cost_usd for r in mine]
        final_failed = [c for c in final_attempts(attempts)
                        if c["combo_key"] == key and c["status"] == "failed"]
        costs += [prices.estimate(c["run_info"]["usage"], combo["litellm_id"]).cost_usd
                  for c in final_failed if (c.get("run_info") or {}).get("usage") is not None]
        if costs:
            unknown = next(("no price for " + r.doc["route_snapshot"]["route"]["litellm_id"]
                            for r in mine if r.cost.cost_usd is None),
                           "no price for " + combo["litellm_id"])
            ops[key]["cost"] = cost_cell(costs, unknown)
    final = final_attempts(projection.attempts)
    selected_final = [c for c in final if c["combo_key"] in keys]
    cov = coverage(group, selected_final, bad)
    if not any(r.parsed.status == "ok" for r in projection.runs):
        raise CompareError(409, "no_completed_runs")
    common = {
        "eval_run_id": eval_run_id,
        "has_human": any(s.gold.counts or s.gold.globals or s.gold.quality_label
                         or s.gold.utterance_codes is not None
                         for s in projection.sessions.values()),
        "combos": [{"combo_key": c["combo_key"], "engine": c["engine"],
                    "model": c.get("model"), "tier": c.get("tier"), "effort": c.get("effort")}
                   for c in selected],
        "coverage": cov,
        # Readable dataset session name (e.g. "high-001") per internal sid, for display only.
        "session_labels": {s["session_id"]: s.get("dataset_session_id") or s["session_id"]
                           for s in group["sessions"]},
        "excluded": [e for e in excluded(final, bad) if e["combo_key"] in keys]
                    + [e for e in metrics.excluded
                       if e["combo_key"] is None or e["combo_key"] in keys],
    }
    return CompareData(loader, projection, selected, keys, skipped, sessions, line_sessions,
                       metrics, ops, common)
