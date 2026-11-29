"""Report-facing metrics: the agreement cells, served as uniform registry rows."""
from collections.abc import Mapping, Sequence
from typing import Any

from ..gold import COUNT_IDS, GLOBAL_IDS
from .agreement import COUNT_ERROR, NO_RUNS, Metrics, kind, mean
from .formulas import compute_summaries
from .registry import MetricResult, Row
from .registry import metric as register_metric


@register_metric("globals_within_1", better="higher")
def globals_within_1(data, combos: Sequence[str], **opts) -> MetricResult:
    """Share of global ratings within one point of the human's (session-balanced)."""
    paired = [s for s in data.sessions if s.human.globals and all(s.runs.get(k) for k in data.keys)]
    rows = []
    for key in combos:
        shares, repeats = [], 0
        for session in paired:
            runs = session.runs[key]
            repeats = max(repeats, len(runs))
            shares.append(sum(abs(run.globals[name] - human) <= 1
                              for name, human in session.human.globals.items()
                              for run in runs) / (len(session.human.globals) * len(runs)))
        reason = "not labeled in this dataset"
        if not paired and any(s.human.globals for s in data.sessions):
            reason = "no paired sessions"
        value = sum(shares) / len(shares) if shares else None
        rows.append(Row("globals_within_1", key, value=value, n=len(shares), repeats=repeats,
                        na=None if value is not None else {"reason": reason}))
    return MetricResult(rows)


def count_bias_pct(data) -> dict[str, dict[str, dict[str, Any]]]:
    """Per count code and combo: signed bias as a percent of the paired sessions' human mean."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for name in COUNT_IDS:
        out[name] = {}
        for key in data.keys:
            cell = data.metrics.cells[name][key]
            # Bias percent uses the same paired sessions as the underlying cell.
            paired = [s for s in data.sessions
                      if name in s.human.counts and all(s.runs.get(k) for k in data.keys)]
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
            runs = s.runs.get(key, ())
            for name in GLOBAL_IDS:
                values = [r.globals[name] for r in runs]
                rows.append(Row("global_ratings", key, item=name, session=s.session_id,
                                value=mean(values) if values else None, n=int(bool(runs)),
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
            runs = s.runs.get(key, ())
            totals = [sum(r.counts.values()) for r in runs]
            rows.append(Row("count_totals", key, session=s.session_id,
                            value=mean(totals) if totals else None, n=int(bool(runs)),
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
