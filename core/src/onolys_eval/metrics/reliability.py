"""Pure More-analysis calculations and fixed, payload-grounded verdict clauses.

Inputs contain only final-attempt, completed run projections. Count error is the sum of
per-code repeat mean misses; sessions carry equal weight. Level agreement also averages
within session first. Repeat agreement counts (session, global) / (session, aligned line)
units with at least two successful repeats. No confidence intervals or composite score.
"""
from collections.abc import Collection, Mapping, Sequence
from itertools import combinations
from typing import Any

from onolys_miti.formula import label_for

from ..gold import COUNT_IDS, GLOBAL_IDS
from .agreement import NO_PAIRED, NOT_LABELED, SessionInput, compute_metrics
from .formulas import SUMMARY_REFERENCES, compute_summaries
from .lines import LineSession
from .operations import SKIPPED_REASON, _valid, frontier
from .registry import MetricResult, Row
from .registry import metric as register_metric

NEEDS_REPEATS = "needs at least two successful repeats"


def observed_range(values: Sequence[float]) -> dict[str, Any]:
    """The observed repeat values only, without statistical interpretation."""
    return {"min": min(values) if values else None, "max": max(values) if values else None,
            "n": len(values)}


def baseline() -> dict[str, Any]:
    return {"value": None, "n": 0, "na": {
        "reason": "needs a second human coder, not in this dataset"}}


def _share(values: Sequence[bool], reason: str) -> dict[str, Any]:
    return {"value": sum(values) / len(values) if values else None, "n": len(values),
            "agree": sum(values), "na": None if values else {"reason": reason}}


def _ok(s, combo):
    return [r for r in s.runs.get(combo, ()) if r.status == "ok"]


def interview_grid(sessions: Sequence[SessionInput], combos: Sequence[str], *,
                   skipped_combos: Collection[str] = ()) -> list[dict[str, Any]]:
    """One cell per interview/combo, retaining unavailable cells with their reason.

    Grid cells use each interview's labeled codes. Aggregate Count error uses the common
    label universe across the dataset, as in compute_metrics.
    """
    rows = []
    for s in sessions:
        cells = {}
        for combo in combos:
            runs = _ok(s, combo)
            reason = SKIPPED_REASON if combo in skipped_combos else (
                NOT_LABELED if not s.human.counts else "no completed runs" if not runs else None)
            errors = [sum(abs(r.counts[k] - v) for k, v in s.human.counts.items()
                          if k in COUNT_IDS) for r in runs] if reason is None else []
            cells[combo] = {"off": sum(errors) / len(errors) if errors else None,
                            "n": int(bool(errors)), "repeats": len(runs),
                            "codes_labeled": len(s.human.counts),
                            "observed": observed_range(errors),
                            "na": {"reason": reason} if reason else None}
        rows.append({"session_id": s.session_id, "cells": cells})
    return rows


def head_to_head(sessions: Sequence[SessionInput], combos: Sequence[str], *,
                 skipped_combos: Collection[str] = ()) -> list[dict[str, Any]]:
    """Pairwise shared cohort, one vote per session, with ties explicitly counted."""
    grid = interview_grid(sessions, combos, skipped_combos=skipped_combos)
    pairs = []
    for a, b in combinations(combos, 2):
        shared = [(row["cells"][a]["off"], row["cells"][b]["off"]) for row in grid
                  if _valid(row["cells"][a], "off") and _valid(row["cells"][b], "off")]
        pairs.append({"a": a, "b": b, "a_closer": sum(x < y for x, y in shared),
                      "b_closer": sum(y < x for x, y in shared),
                      "ties": sum(x == y for x, y in shared), "n": len(shared),
                      "na": None if shared else {"reason": NO_PAIRED}})
    return pairs


def length_series(grid: Sequence[Mapping[str, Any]], line_sessions: Sequence[LineSession]
                  ) -> list[dict[str, Any]]:
    """Coded-span length from saved transcript turns (all speakers), never estimated.

    Sessions without a saved coded-span transcript are omitted rather than given length 0.
    """
    lengths = {s.session_id: {"turns": len(s.turns),
                              "words": sum(len(t.text.split()) for t in s.turns)}
               for s in line_sessions}
    return [{"session_id": row["session_id"], "combo_key": combo, "off": cell["off"],
             **lengths[row["session_id"]], "n": cell["n"], "repeats": cell["repeats"]}
            for row in grid if row["session_id"] in lengths
            for combo, cell in row["cells"].items() if _valid(cell, "off")]


def _levels(sessions, combo):
    result = {}
    for metric, reference in SUMMARY_REFERENCES.items():
        shares, observed = [], []
        for s in sessions:
            gold_value = compute_summaries(s.human.counts, s.human.globals)[metric]
            gold_level = label_for(gold_value, reference)
            runs = _ok(s, combo)
            values = [compute_summaries(r.counts, r.globals)[metric] for r in runs]
            if gold_level is None or not values or any(v is None for v in values):
                continue
            shares.append(sum(label_for(v, reference) == gold_level for v in values) / len(values))
            observed.extend(values)
        result[metric] = {"value": sum(shares) / len(shares) if shares else None,
                          "n": len(shares), "observed": observed_range(observed),
                          "na": None if shares else {"reason": "no defined human and run summaries"}}
    return result


def _repeat_agreement(sessions, line_sessions, combo):
    globals_agree, lines_agree = [], []
    for s in sessions:
        runs = _ok(s, combo)
        if len(runs) >= 2:
            for key in GLOBAL_IDS:
                if all(key in r.globals for r in runs):
                    globals_agree.append(len({r.globals[key] for r in runs}) == 1)
    for s in line_sessions:
        runs = _ok(s, combo)
        if len(runs) < 2 or not all(r.has_lines for r in runs):
            continue
        labeled = {label.turn_id for label in s.human.utterance_codes or ()}
        universe = frozenset(s.human.counts)
        for t in s.turns:
            if t.is_clinician and t.id in labeled:
                codes = {r.turn_codes.get(t.id, frozenset()) & universe for r in runs}
                lines_agree.append(len(codes) == 1)
    return {"globals": _share(globals_agree, NEEDS_REPEATS),
            "lines": _share(lines_agree, NEEDS_REPEATS)}


def reliability(sessions: Sequence[SessionInput], combos: Sequence[str], *,
                line_sessions: Sequence[LineSession] = (),
                operations: Mapping[str, Mapping[str, Any]] | None = None,
                skipped_combos: Collection[str] = ()) -> dict[str, Any]:
    """Pack-level agreement is session-balanced; repeats agree by exact rating/code set."""
    result = {}
    for combo in combos:
        usable = [] if combo in skipped_combos else sessions
        usable_lines = [] if combo in skipped_combos else line_sessions
        result[combo] = {"levels": _levels(usable, combo),
                         "repeat_agreement": _repeat_agreement(usable, usable_lines, combo),
                         "na": {"reason": SKIPPED_REASON} if combo in skipped_combos else None,
                         **{k: v for k, v in (operations or {}).get(combo, {}).items()
                            if k in ("failures", "time")}}
    return result


def build_verdict(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Fixed Count-error clauses, only from payload['count_error'] and skipped_combos.

    No metric is inferred from other measurements, and an unavailable/skipped/empty cell
    can never win. Exact values and n are repeated unchanged in structured claims.
    """
    cells = payload.get("count_error", {})
    eligible = {c: v for c, v in cells.items() if c not in payload.get("skipped_combos", ())
                and _valid(v, "off")}
    if not eligible:
        return []
    low = min(v["off"] for v in eligible.values())
    winners = [(c, v) for c, v in eligible.items() if v["off"] == low]
    clauses = []
    for combo, cell in winners:
        n = cell["n"]
        prefix = "Lowest Count error" if len(winners) == 1 else "Tied lowest Count error"
        clauses.append({"text": f"{prefix}: {combo} ({cell['off']}; {n} "
                        f"{'session' if n == 1 else 'sessions'}).",
                        "claims": [{"metric": "count_error", "combo": combo,
                                    "value": cell["off"], "n": n}]})
    return clauses


def compute_analysis(sessions: Sequence[SessionInput], combos: Sequence[str],
                     operations: Mapping[str, Mapping[str, Any]], *,
                     line_sessions: Sequence[LineSession] = (), skipped_combos: Collection[str] = ()
                     ) -> dict[str, Any]:
    """JSON-ready analysis payload. Skipped providers are excluded before cohort selection."""
    active = [c for c in combos if c not in skipped_combos]
    errors = compute_metrics(sessions, active).cells["count_error"] if active else {}
    for combo in combos:
        if combo in skipped_combos:
            errors[combo] = {"off": None, "n": 0, "na": {"reason": SKIPPED_REASON}}
    grid = interview_grid(sessions, combos, skipped_combos=skipped_combos)
    payload = {"count_error": errors, "skipped_combos": sorted(skipped_combos),
               "frontier": frontier(errors, operations, skipped_combos=skipped_combos),
               "baseline": baseline(),
               "reliability": reliability(sessions, combos, operations=operations,
                   line_sessions=line_sessions, skipped_combos=skipped_combos),
               "head_to_head": head_to_head(sessions, combos, skipped_combos=skipped_combos),
               "grid": grid, "error_vs_length": length_series(grid, line_sessions)}
    payload["verdict"] = build_verdict(payload)
    return payload


# ---- Report-facing metrics: the analysis pieces, served as uniform rows -----------------------


def _na(reason: str | None) -> dict[str, str] | None:
    return {"reason": reason} if reason else None


@register_metric("level_agreement", better="higher")
def level_agreement(data, combos: Sequence[str], **opts) -> MetricResult:
    """Share of sessions whose summary lands on the human's level, per summary metric."""
    rows = []
    for combo in combos:
        if combo in data.skipped:
            rows.append(Row("level_agreement", combo, na={"reason": SKIPPED_REASON}))
            continue
        for item, cell in _levels(data.sessions, combo).items():
            rows.append(Row("level_agreement", combo, item=item, value=cell["value"],
                            n=cell["n"], na=cell["na"], extra={"observed": cell["observed"]}))
    return MetricResult(rows)


@register_metric("repeat_agreement", better="higher")
def repeat_agreement(data, combos: Sequence[str], **opts) -> MetricResult:
    """Share of ratings (globals) and aligned lines whose repeats all agree exactly."""
    rows = []
    for combo in combos:
        if combo in data.skipped:
            rows.append(Row("repeat_agreement", combo, na={"reason": SKIPPED_REASON}))
            continue
        for item, cell in _repeat_agreement(data.sessions, data.line_sessions, combo).items():
            rows.append(Row("repeat_agreement", combo, item=item, value=cell["value"],
                            n=cell["n"], na=cell["na"], extra={"agree": cell["agree"]}))
    return MetricResult(rows)


@register_metric("head_to_head", better="higher")
def head_to_head_rows(data, combos: Sequence[str], **opts) -> MetricResult:
    """Pairwise shared cohort: `combo` is a, `item` is b, `value` counts sessions where a is closer."""
    rows = [Row("head_to_head", p["a"], item=p["b"], value=p["a_closer"], n=p["n"], na=p["na"],
                extra={"b_closer": p["b_closer"], "ties": p["ties"]})
            for p in head_to_head(data.sessions, combos, skipped_combos=data.skipped)]
    return MetricResult(rows)


@register_metric("interview_miss", better="lower")
def interview_miss(data, combos: Sequence[str], **opts) -> MetricResult:
    """Count error per interview and combo, on each interview's own labeled codes."""
    rows = []
    for entry in interview_grid(data.sessions, combos, skipped_combos=data.skipped):
        for combo, cell in entry["cells"].items():
            rows.append(Row("interview_miss", combo, session=entry["session_id"],
                            value=cell["off"], n=cell["n"], repeats=cell["repeats"],
                            na=cell["na"], extra={"codes_labeled": cell["codes_labeled"],
                                                  "observed": cell["observed"]}))
    return MetricResult(rows)


@register_metric("error_vs_length", better="lower")
def error_vs_length(data, combos: Sequence[str], **opts) -> MetricResult:
    """Count error against session length (turns and words of the saved coded span)."""
    grid = interview_grid(data.sessions, combos, skipped_combos=data.skipped)
    return MetricResult([Row("error_vs_length", p["combo_key"], session=p["session_id"],
                             value=p["off"], n=p["n"], repeats=p["repeats"],
                             extra={"turns": p["turns"], "words": p["words"]})
                         for p in length_series(grid, data.line_sessions)])


@register_metric("baseline", better="higher")
def baseline_row(data, combos: Sequence[str], **opts) -> MetricResult:
    """Human-vs-human baseline; n/a until a dataset has a second coder."""
    cell = baseline()
    return MetricResult([Row("baseline", "", value=cell["value"], n=cell["n"], na=cell["na"])])


@register_metric("frontier", better="lower")
def frontier_rows(data, combos: Sequence[str], **opts) -> MetricResult:
    """Cost against Count error: `value` is cost per run, `extra.status` says where the combo sits."""
    errors = {k: data.metrics.cells["count_error"][k] for k in combos}
    result = frontier(errors, data.ops, skipped_combos=data.skipped)
    rows = []
    for status in ("points", "dominated", "unpriced", "unavailable"):
        for p in result[status]:
            rows.append(Row("frontier", p["combo_key"], value=p.get("cost_per_run_usd"),
                            n=p["n"], na=p.get("na"),
                            extra={"status": status, "count_error": p.get("count_error"),
                                   "cost_n": p.get("cost_n")}))
    return MetricResult(rows)


@register_metric("verdict", better="lower")
def verdict(data, combos: Sequence[str], **opts) -> MetricResult:
    """The combos with the lowest Count error, each with its fixed sentence."""
    errors = {k: data.metrics.cells["count_error"][k] for k in combos}
    clauses = build_verdict({"count_error": errors, "skipped_combos": sorted(data.skipped)})
    return MetricResult([Row("verdict", c["claims"][0]["combo"], value=c["claims"][0]["value"],
                             n=c["claims"][0]["n"],
                             extra={"text": c["text"], "claims": c["claims"]})
                         for c in clauses])
