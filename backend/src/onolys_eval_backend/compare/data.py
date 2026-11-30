"""Session metrics, operations and the n/a reasons for the selected runs."""
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from onolys_eval.metrics.agreement import NOT_LABELED, SessionInput, compute_metrics
from onolys_eval.metrics.lines import LineSession, line_cohort, line_result
from onolys_eval.metrics.operations import (
    cost_cell,
    coverage,
    excluded,
    final_attempts,
    gate,
    operational,
    split_parsed,
)
from onolys_eval.metrics.slots import SlotMetrics, compute_slot_metrics
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.errors import CompareError, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection
from onolys_eval_backend.costs import PriceBook

NO_LINE_LABELS = "no human line labels"


@dataclass
class CompareData:
    """Everything the metrics read for one selection of eval runs."""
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

    @cached_property
    def slot_result(self) -> SlotMetrics:
        """Slot metrics of the paired cohort, computed once for all slot metrics."""
        codes, keys, paired = line_cohort(self)
        return compute_slot_metrics(paired, keys, codes)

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


def load_projection(loader: CompareLoader, run_ids: Sequence[str]) -> CompareProjection:
    """Load saved runs and check that the selection is ready for comparison."""
    try:
        projection = loader.load(run_ids)
    except SourceNotFound:
        raise CompareError(404, "not_found") from None
    except GoldHashMismatch:
        raise CompareError(409, "gold_changed") from None
    except ReadLimitExceeded:
        raise CompareError(409, "compare_limit_exceeded") from None
    code = gate(projection.group, projection.attempts)
    if code:
        raise CompareError(409, code)
    return projection


def load_compare_data(loader: CompareLoader, prices: PriceBook,
                      run_ids: Sequence[str]) -> CompareData:
    """Read selected runs and compute session metrics and operations."""
    projection = load_projection(loader, run_ids)
    group = projection.group
    available = {c["combo_key"]: c for c in group["combos"]}
    keys = list(run_ids)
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
    cov = coverage(group, final, bad)
    progress = group["progress"]
    if (progress["done_units"] < progress["total_units"]
            or any(c["status"] != "done" for c in selected)):
        cov["eval_status"] = "partial"
    common = {
        "run_ids": keys,
        "pairing": {"paired": sum(all(key in result for key in keys) for result in runs.values()),
                    "of": group["session_count"]},
        "has_human": any(s.gold.counts or s.gold.globals or s.gold.quality_label
                         or s.gold.utterance_codes is not None
                         for s in projection.sessions.values()),
        "combos": [{field: c.get(field) for field in (
            "combo_key", "label", "engine", "engine_version", "status", "failed_units",
            "model", "tier", "effort")} for c in selected],
        "coverage": cov,
        "session_labels": {s["session_id"]: s["dataset_session_id"]
                           for s in group["sessions"]},
        "excluded": excluded(final, bad) + metrics.excluded,
    }
    return CompareData(loader, projection, selected, keys, sessions, line_sessions,
                       metrics, ops, common)
