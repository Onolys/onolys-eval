"""Agreement with the human coder: pure scoring of authorable values, reused by all adapters.

Differences are ours minus gold. Aggregates give each session equal weight per
key, excluding pairs where either side is null; ``n`` counts valid pairs. All
returned comparisons and aggregates contain only JSON-native values.
"""
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypedDict

from pydantic import Field

from .._contracts import Contract
from ..gold import (
    COUNT_IDS,
    GLOBAL_IDS,
    CountId,
    GlobalId,
    Globals,
    Gold,
    Number,
    QualityLabel,
)
from ..summary.gold_view import GoldProjection
from .formulas import SUMMARY_FORMULAS, compute_summaries
from .registry import MetricResult, Row, mark_best_cells
from .registry import metric as register_metric

if TYPE_CHECKING:  # run_report -> adapters -> this module: annotation only, no import cycle
    from ..summary.run_report import ParsedRun

# Gold counts remain strict integers; lean multi-run reports expose count means.
ScoreCount = Annotated[int | float, Field(ge=0, allow_inf_nan=False)]
ScoreCounts = Annotated[dict[CountId, ScoreCount], Field(min_length=10, max_length=10)]


class Scores(Contract):
    """Adapter boundary: complete counts/globals and optional supplied summaries.

    Summaries are accepted for adapter convenience but recomputed for comparison
    from the authorable counts/globals; engine-computed values never affect scores.
    """

    counts: ScoreCounts
    globals: Globals
    summaries: dict[str, Number | None] = Field(default_factory=dict)


class PartialScores(Contract):
    """Possibly partial human labels; missing or null entries are "not labeled".

    Gold counts/globals may omit keys or hold nulls; those fields are skipped in
    comparisons and aggregates rather than treated as zero.
    """

    counts: dict[CountId, ScoreCount | None] = Field(default_factory=dict)
    globals: dict[GlobalId, Annotated[int, Field(ge=1, le=5)] | None] | None = None
    summaries: dict[str, Number | None] = Field(default_factory=dict)  # ignored; recomputed
    quality_label: QualityLabel | None = None


def gold_scores(gold: Gold) -> PartialScores:
    """Project a gold file to its comparable (possibly partial) labels."""
    return PartialScores(counts=dict(gold.counts), globals=gold.globals,
                         quality_label=gold.quality_label)


class Difference(TypedDict):
    gold: float | int | None
    ours: float | int | None
    diff: float | int | None
    abs_diff: float | int | None


class SessionComparison(TypedDict):
    schema: Literal["compare.v1"]
    quality_label: QualityLabel | None
    counts: dict[str, Difference]
    globals: dict[str, Difference]
    summaries: dict[str, Difference]
    notes: list[str]


class ErrorMetrics(TypedDict):
    mae: float | None
    mean_bias: float | None
    n: int


class WithinOne(TypedDict):
    n: int
    total: int
    fraction: float | None


class GlobalMetrics(ErrorMetrics):
    within_1: WithinOne


class Aggregate(TypedDict):
    n: int
    counts: dict[str, ErrorMetrics]
    globals: dict[str, GlobalMetrics]
    summaries: dict[str, ErrorMetrics]


def _differences(gold: Mapping[str, float | int | None],
                 ours: Mapping[str, float | int | None]) -> dict[str, Difference]:
    rows = {}
    for key, reference in gold.items():
        value = ours.get(key)
        diff = None if reference is None or value is None else value - reference
        rows[key] = Difference(gold=reference, ours=value, diff=diff,
                               abs_diff=None if diff is None else abs(diff))
    return rows


def _complete(values: Mapping[str, float | int | None] | None,
              ids: tuple[str, ...]) -> dict[str, float | int | None]:
    return {key: (values or {}).get(key) for key in ids}


def compare(gold: Scores | PartialScores, ours: Scores | PartialScores) -> SessionComparison:
    """Compare two adapters' values, recomputing all summaries with the same pack.

    Only fields present (non-null) on both sides yield a difference; others keep
    their value(s) but a null diff, so they drop out of every aggregate.
    """
    gold_counts, gold_globals = _complete(gold.counts, COUNT_IDS), _complete(gold.globals, GLOBAL_IDS)
    our_counts, our_globals = _complete(ours.counts, COUNT_IDS), _complete(ours.globals, GLOBAL_IDS)
    return SessionComparison(
        schema="compare.v1",
        quality_label=getattr(gold, "quality_label", None),
        counts=_differences(gold_counts, our_counts),
        globals=_differences(gold_globals, our_globals),
        summaries=_differences(compute_summaries(gold_counts, gold_globals),
                               compute_summaries(our_counts, our_globals)),
        notes=[
            ("Gold uses one consensus coder; measured agreement is limited by this reference "
             "and does not establish inter-rater reliability or official MITI validation."),
            ("Rule mismatch: engine volley rules and CASAA row coding can produce different "
             "counts even when the same words are identified."),
        ],
    )


def _errors(rows: Iterable[Difference]) -> ErrorMetrics:
    diffs = [row["diff"] for row in rows if row["diff"] is not None]
    n = len(diffs)
    return ErrorMetrics(mae=sum(abs(diff) for diff in diffs) / n if n else None,
                        mean_bias=sum(diffs) / n if n else None, n=n)


def summarize_comparison(comparison: SessionComparison) -> tuple[float | None, int, int, int]:
    """(count MAE, counts compared, globals within 1, globals compared) of one comparison."""
    count_diffs = [r["abs_diff"] for r in comparison["counts"].values() if r["abs_diff"] is not None]
    global_diffs = [r["abs_diff"] for r in comparison["globals"].values()
                    if r["abs_diff"] is not None]
    mae = sum(count_diffs) / len(count_diffs) if count_diffs else None
    return mae, len(count_diffs), sum(diff <= 1 for diff in global_diffs), len(global_diffs)


def aggregate(comparisons: Iterable[SessionComparison]) -> Aggregate:
    """Aggregate comparisons per key; empty inputs retain stable keys with n=0."""
    sessions = list(comparisons)
    counts = {key: _errors(session["counts"][key] for session in sessions)
              for key in COUNT_IDS}
    summaries = {key: _errors(session["summaries"][key] for session in sessions)
                 for key, _ in SUMMARY_FORMULAS}
    globals_ = {}
    for key in GLOBAL_IDS:
        rows = [session["globals"][key] for session in sessions]
        errors = _errors(rows)
        within = sum(row["abs_diff"] <= 1 for row in rows if row["abs_diff"] is not None)
        globals_[key] = GlobalMetrics(
            **errors, within_1=WithinOne(n=within, total=errors["n"],
                                        fraction=within / errors["n"] if errors["n"] else None))
    return Aggregate(n=len(sessions), counts=counts, globals=globals_, summaries=summaries)


# Session-balanced metrics over parsed runs. Pure: no I/O, no clock.
#
# One counting rule: per session and combo, the miss is the mean over that combo's repeats of
# |repeat value - human| (repeat values are never averaged first); sessions then count equally.
# R:Q, %CR and the other pack summaries are computed per repeat (`compare` / `compute_summaries`),
# then missed against the human's. A repeat with an undefined ratio (division by zero) makes that
# session n/a for that combo and metric; it is reported in `excluded`, never counted as 0.

COUNT_TOLERANCE = 0.6  # lines, inclusive
GLOBAL_TOLERANCE = 0.4  # points, inclusive
COUNT_ERROR = "count_error"

NOT_LABELED = "not labeled in this dataset"
NEEDS_GLOBALS = "needs cct, sst, partnership, empathy"
NO_QUESTIONS = "no Questions in this session"
NO_REFLECTIONS = "no reflections in this session"
NO_PAIRED = "no paired sessions"
NO_RUNS = "no completed runs"

_NEEDS = {key: frozenset(re.findall(r"[a-z_]+", expr)) for key, expr in SUMMARY_FORMULAS}
_GLOBAL_DERIVED = ("technical", "relational")
_UNDEFINED_REASON = {"reflection_question_ratio": NO_QUESTIONS, "pct_cr": NO_REFLECTIONS}
METRICS = (*COUNT_IDS, *GLOBAL_IDS, *_NEEDS)


def kind(metric: str) -> str:
    """count | global | ratio | total (lines-scaled count sum)."""
    if metric in COUNT_IDS:
        return "count"
    if metric in GLOBAL_IDS or metric in _GLOBAL_DERIVED:
        return "global"
    return "ratio" if metric in _UNDEFINED_REASON else "total"


def _tolerance(metric: str) -> float | None:
    k = kind(metric)
    return COUNT_TOLERANCE if k in ("count", "total") else GLOBAL_TOLERANCE if k == "global" else None


@dataclass(frozen=True)
class SessionInput:
    session_id: str
    human: GoldProjection
    runs: "Mapping[str, Sequence[ParsedRun]]"  # combo_key -> final-attempt done runs (repeats)


@dataclass
class Metrics:
    cells: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)  # metric -> combo -> cell
    cohorts: dict[str, dict[str, int]] = field(default_factory=dict)  # metric -> {paired, of}
    human: dict[str, dict[str, Any]] = field(default_factory=dict)  # metric -> {min, max, n}
    excluded: list[dict[str, Any]] = field(default_factory=list)  # {session_id, combo_key, metric, reason}


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _labeled(human: GoldProjection, metric: str) -> bool:
    if metric in COUNT_IDS:
        return metric in human.counts
    if metric in GLOBAL_IDS:
        return metric in human.globals
    return all(k in human.counts or k in human.globals for k in _NEEDS[metric])


def _na_reason(metric: str) -> str:
    return NEEDS_GLOBALS if metric in _GLOBAL_DERIVED else NOT_LABELED


def _na_cell(reason: str, of: int = 0, repeats: int = 0) -> dict[str, Any]:
    return {"value": None, "off": None, "bias": None, "n": 0, "of": of, "repeats": repeats,
            "within_tolerance": None, "best": False, "na": {"reason": reason}}


def _rows(cmp: Mapping[str, Any], metric: str) -> Mapping[str, Any]:
    section = "counts" if metric in COUNT_IDS else "globals" if metric in GLOBAL_IDS else "summaries"
    return cmp[section][metric]


def _bucket(abs_diff: float) -> str:
    return "same" if abs_diff == 0 else "off1" if abs_diff <= 1 else "off2plus"


def compute_metrics(sessions: Sequence[SessionInput], combos: Sequence[str]) -> Metrics:
    """Session-balanced metrics over the requested `combos` (cohort is computed over that set)."""
    out = Metrics()
    # comparisons[session][combo] -> one `compare` result per repeat
    comparisons: dict[str, dict[str, list]] = {}
    for s in sessions:
        human = PartialScores(counts=dict(s.human.counts), globals=dict(s.human.globals) or None)
        comparisons[s.session_id] = {
            c: [compare(human, PartialScores(counts=dict(r.counts), globals=dict(r.globals)))
                for r in s.runs.get(c, ()) if r.status == "ok"]
            for c in combos}
    sess = {s.session_id: s for s in sessions}
    paired_ids = [sid for sid in sess if all(comparisons[sid][c] for c in combos)]

    for metric in METRICS:
        labeled = [sid for sid in sess if _labeled(sess[sid].human, metric)]
        # a human value that is undefined (e.g. human Question 0) cannot be missed against
        defined = []
        undefined = False
        for sid in labeled:
            if sid not in paired_ids:
                continue
            cmps = [c for combo in combos for c in comparisons[sid][combo]]
            if _rows(cmps[0], metric)["gold"] is None:
                out.excluded.append({"session_id": sid, "combo_key": None, "metric": metric,
                                     "reason": _UNDEFINED_REASON.get(metric, NOT_LABELED)})
                undefined = True
                continue
            invalid_combos = [combo for combo in combos
                              if any(_rows(c, metric)["diff"] is None
                                     for c in comparisons[sid][combo])]
            for combo in invalid_combos:
                out.excluded.append({"session_id": sid, "combo_key": combo, "metric": metric,
                                     "reason": _UNDEFINED_REASON.get(metric, NOT_LABELED)})
            if invalid_combos:
                undefined = True
                continue
            defined.append(sid)
        out.cohorts[metric] = {"paired": len(defined), "of": len(labeled)}
        human_vals = [_rows(comparisons[sid][combos[0]][0], metric)["gold"] for sid in defined] \
            if combos and defined else []
        out.human[metric] = {"min": min(human_vals) if human_vals else None,
                             "max": max(human_vals) if human_vals else None, "n": len(human_vals)}
        row = {}
        for combo in combos:
            if not labeled:
                row[combo] = _na_cell(_na_reason(metric))
                continue
            if not defined:
                reason = (_UNDEFINED_REASON.get(metric, NOT_LABELED) if undefined
                          else NO_PAIRED if paired_ids else NO_RUNS)
                row[combo] = _na_cell(reason, of=len(labeled))
                continue
            row[combo] = _cell(metric, combo, defined, comparisons, labeled)
        mark_best_cells(row, "lower", "off")
        out.cells[metric] = row

    out.cells[COUNT_ERROR] = _count_error(sess, combos, comparisons, paired_ids)
    return out


def _cell(metric, combo, defined, comparisons, labeled) -> dict[str, Any]:
    misses, biases, means, repeat_values, shares = [], [], [], [], []
    repeats = 0
    for sid in defined:
        rows = [_rows(c, metric) for c in comparisons[sid][combo]]
        repeats = max(repeats, len(rows))
        misses.append(_mean([r["abs_diff"] for r in rows]))
        biases.append(_mean([r["diff"] for r in rows]))
        means.append(_mean([r["ours"] for r in rows]))
        repeat_values += [r["ours"] for r in rows]
        if metric in GLOBAL_IDS:
            shares.append({b: sum(_bucket(r["abs_diff"]) == b for r in rows) / len(rows)
                           for b in ("same", "off1", "off2plus")})
    if not misses:
        return _na_cell(_UNDEFINED_REASON.get(metric, NO_PAIRED), of=len(labeled))
    off, tol = _mean(misses), _tolerance(metric)
    cell = {"value": None if kind(metric) == "global" else _mean(means), "off": off,
            "bias": _mean(biases), "n": len(misses), "of": len(labeled), "repeats": repeats,
            "within_tolerance": None if tol is None else off <= tol, "best": False, "na": None,
            "observed": {"min": min(repeat_values), "max": max(repeat_values),
                         "n": len(repeat_values)}}
    if shares:
        buckets = {b: _mean([s[b] for s in shares]) for b in ("same", "off1", "off2plus")}
        cell["buckets"] = buckets
        cell["within_1"] = buckets["same"] + buckets["off1"]
    return cell


def _count_error(sess, combos, comparisons, paired_ids) -> dict[str, dict[str, Any]]:
    """Sum over labeled codes of the per-code session miss, averaged over cohort sessions."""
    with_labels = [sid for sid in sess if sess[sid].human.counts]
    codes = [c for c in COUNT_IDS if with_labels and all(c in sess[sid].human.counts for sid in with_labels)]
    cohort = [sid for sid in with_labels if sid in paired_ids]
    if not codes:
        row = {c: _na_cell(NOT_LABELED) for c in combos}
        for cell in row.values():
            cell["codes_labeled"] = 0
        return row
    row = {}
    for combo in combos:
        if not cohort:
            cell = _na_cell(NO_PAIRED if paired_ids else NO_RUNS, of=len(with_labels))
        else:
            per_session, signed = [], []
            for sid in cohort:
                cmps = comparisons[sid][combo]
                per_session.append(sum(_mean([c["counts"][k]["abs_diff"] for c in cmps]) for k in codes))
                signed.append(sum(_mean([c["counts"][k]["diff"] for c in cmps]) for k in codes))
            cell = {"value": None, "off": _mean(per_session), "bias": _mean(signed), "n": len(cohort),
                    "of": len(with_labels), "repeats": max(len(comparisons[s][combo]) for s in cohort),
                    "within_tolerance": None, "best": False, "na": None}
        cell["codes_labeled"] = len(codes)
        cell["codes_total"] = len(COUNT_IDS)
        row[combo] = cell
    mark_best_cells(row, "lower", "off")
    return row


@register_metric("globals_within_1", better="higher")
def globals_within_1(data, combos: Sequence[str], **opts) -> MetricResult:
    """Share of global ratings within one point of the human's (session-balanced)."""
    active = [k for k in data.keys if k not in data.skipped]
    paired = [s for s in data.sessions if s.human.globals and all(s.runs.get(k) for k in active)]
    rows = []
    for key in combos:
        skipped = key in data.skipped
        shares, repeats = [], 0
        if not skipped:
            for session in paired:
                runs = session.runs[key]
                repeats = max(repeats, len(runs))
                shares.append(sum(abs(run.globals[name] - human) <= 1
                                  for name, human in session.human.globals.items()
                                  for run in runs) / (len(session.human.globals) * len(runs)))
        reason = "skipped: provider unavailable" if skipped else "not labeled in this dataset"
        if not paired and any(s.human.globals for s in data.sessions) and not skipped:
            reason = "no paired sessions"
        value = sum(shares) / len(shares) if shares else None
        rows.append(Row("globals_within_1", key, value=value, n=len(shares), repeats=repeats,
                        na=None if value is not None else {"reason": reason}))
    return MetricResult(rows)


def count_bias_pct(data) -> dict[str, dict[str, dict[str, Any]]]:
    """Per count code and combo: signed bias as a percent of the paired sessions' human mean."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    paired_keys = [k for k in data.keys if k not in data.skipped]
    for name in COUNT_IDS:
        out[name] = {}
        for key in data.keys:
            cell = data.metrics.cells[name][key]
            # Bias percent uses the same paired sessions as the underlying cell.
            paired = [s for s in data.sessions
                      if name in s.human.counts and all(s.runs.get(k) for k in paired_keys)]
            human = sum(s.human.counts[name] for s in paired) / len(paired) if paired else 0
            out[name][key] = {"value": cell["bias"] / human * 100
                              if cell["bias"] is not None and human else None,
                              "n": cell["n"], "na": cell["na"] or (
                                  None if human else {"reason": "human count is zero"})}
    return out


def paired_human(metrics: Metrics, name: str) -> dict[str, Any]:
    """Human mean on the cohort of a count cell: AI mean minus the session-balanced signed bias.

    Reuses the calculated cell values instead of selecting a second cohort."""
    cells = metrics.cells[name].values()
    cell = next((c for c in cells if c["value"] is not None), None)
    reason = next((c["na"] for c in metrics.cells[name].values() if c["na"]),
                  {"reason": "no paired sessions"})
    return {**metrics.human[name],
            "value": cell["value"] - cell["bias"] if cell else None,
            "na": None if cell else reason}


# ---- Report-facing metrics: the cells above, served as uniform rows -------------------------

ITEM_GROUPS: dict[str, tuple[str, ...]] = {
    "counts": tuple(COUNT_IDS), "globals": tuple(GLOBAL_IDS),
    "ratios": ("reflection_question_ratio", "pct_cr")}
_LIFTED = {"off": "value", "n": "n", "of": "of", "repeats": "repeats", "na": "na", "best": "best"}


def _cell_row(metric_id: str, combo: str, cell: Mapping[str, Any], **fields: Any) -> Row:
    """One cell as a row: `off` is the row value; other cell fields ride in `extra`
    (the AI mean, which the cell calls `value`, is `mean`)."""
    extra = {("mean" if k == "value" else k): v for k, v in cell.items() if k not in _LIFTED}
    extra.update(fields.pop("extra", {}))
    return Row(metric_id, combo, value=cell["off"], n=cell["n"], of=cell["of"],
               repeats=cell["repeats"], na=cell["na"], extra=extra, **fields)


@register_metric("count_error", better="lower")
def count_error(data, combos: Sequence[str], **opts) -> MetricResult:
    """Sum over labeled codes of the per-code session miss, averaged over the paired sessions."""
    cells = data.metrics.cells[COUNT_ERROR]
    return MetricResult([_cell_row("count_error", key, cells[key]) for key in combos])


def human_values(data, name: str) -> list[dict[str, Any]]:
    """Each session's human value for one item, summaries recomputed from its labels."""
    values = []
    for session in data.sessions:
        raw = {**session.human.counts, **session.human.globals,
               **compute_summaries(session.human.counts, session.human.globals)}
        if raw.get(name) is not None:
            values.append({"session_id": session.session_id, "value": raw[name]})
    return values


def _items(items: Sequence[str]) -> list[str]:
    out = []
    for item in items:
        out += ITEM_GROUPS.get(item, (item,))
    known = {i for group in ITEM_GROUPS.values() for i in group}
    unknown = [i for i in out if i not in known]
    if unknown:
        raise ValueError(f"unknown item {unknown[0]!r}")
    return out


@register_metric("item_miss", better="lower")
def item_miss(data, combos: Sequence[str], items: Sequence[str] = tuple(ITEM_GROUPS), **opts
              ) -> MetricResult:
    """Mean miss against the human per item and combo, over the item's paired sessions.

    `items` lists item ids or the groups counts, globals, ratios."""
    rows = []
    for name in _items(items):
        human = {**data.metrics.human[name], "values": human_values(data, name)}
        extra = {"kind": kind(name), "human": human, "cohort": data.metrics.cohorts[name]}
        if name in COUNT_IDS:
            extra["paired_human"] = paired_human(data.metrics, name)
        rows += [_cell_row("item_miss", key, data.metrics.cells[name][key], item=name,
                           extra=dict(extra)) for key in combos]
    return MetricResult(rows)


@register_metric("count_bias", better="lower")
def count_bias(data, combos: Sequence[str], **opts) -> MetricResult:
    """Signed bias per count code as a percent of the paired sessions' human mean."""
    pct = count_bias_pct(data)
    return MetricResult([Row("count_bias", key, item=name, value=pct[name][key]["value"],
                             n=pct[name][key]["n"], na=pct[name][key]["na"])
                         for name in COUNT_IDS for key in combos])


@register_metric("global_ratings", better="lower")
def global_ratings(data, combos: Sequence[str], **opts) -> MetricResult:
    """Each repeat's rating per session, combo and global item; `value` is the repeat mean."""
    rows = []
    for s in data.sessions:
        for key in combos:
            runs = s.runs.get(key, ()) if key not in data.skipped else ()
            for name in GLOBAL_IDS:
                values = [r.globals[name] for r in runs]
                rows.append(Row("global_ratings", key, item=name, session=s.session_id,
                                value=_mean(values) if values else None, n=int(bool(runs)),
                                repeats=len(runs),
                                na=None if runs else {"reason": NO_RUNS},
                                extra={"human": s.human.globals.get(name), "values": values}))
    return MetricResult(rows)


@register_metric("count_totals", better="lower")
def count_totals(data, combos: Sequence[str], **opts) -> MetricResult:
    """Each repeat's counts per session and combo; `value` is the mean total over repeats."""
    rows = []
    for s in data.sessions:
        for key in combos:
            runs = s.runs.get(key, ()) if key not in data.skipped else ()
            totals = [sum(r.counts.values()) for r in runs]
            rows.append(Row("count_totals", key, session=s.session_id,
                            value=_mean(totals) if totals else None, n=int(bool(runs)),
                            repeats=len(runs), na=None if runs else {"reason": NO_RUNS},
                            extra={"human": dict(s.human.counts),
                                   "values": [dict(r.counts) for r in runs]}))
    return MetricResult(rows)


@register_metric("rationale_count", better="lower")
def rationale_count(data, combos: Sequence[str], **opts) -> MetricResult:
    """How many rationale instances each combo produced per code (codes it never used: no row)."""
    counts: dict[tuple[str, str], int] = {}
    for run in data.projection.runs:
        key = run.cell["combo_key"]
        if key in combos and run.parsed.status == "ok":
            for instance in run.parsed.instances:
                counts[(instance.code, key)] = counts.get((instance.code, key), 0) + 1
    return MetricResult([Row("rationale_count", key, item=code, value=n, n=n)
                         for (code, key), n in counts.items()])
