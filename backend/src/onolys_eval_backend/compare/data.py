"""Compare data: combo selection, session metrics, operations and the n/a reasons."""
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
    operational,
    split_parsed,
)
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.errors import CompareError, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection
from onolys_eval_backend.costs import PriceBook

NO_LINE_LABELS = "no human line labels"


@dataclass
class CompareData:
    """Everything the metrics read for one eval run and one combo selection."""
    loader: CompareLoader
    projection: CompareProjection
    combos: list
    keys: list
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
    metrics = compute_metrics(sessions, keys)
    # Operational metadata comes from saved run records for completed runs, including their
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
    return CompareData(loader, projection, selected, keys, sessions, line_sessions,
                       metrics, ops, common)
