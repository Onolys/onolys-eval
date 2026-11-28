"""The one contract every metric shares: a decorated function returning uniform rows.

A metric is registered with its id, which direction is better and what data it needs.
The registry (a plain dict) marks `best` from `better`, and turns an unmet need into rows
that carry an n/a reason instead of raising.
"""
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

Better = Literal["higher", "lower"]


@dataclass
class Row:
    """One cell of a metric: a combo, optionally for one item or one session."""
    metric: str
    combo: str
    item: str | None = None
    session: str | None = None
    value: float | None = None
    n: int = 0
    of: int = 0
    repeats: int = 0
    na: dict[str, str] | None = None
    best: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class MetricResult:
    rows: list[Row]
    cohort: dict[str, int] | None = None  # {paired, of}
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Metric:
    id: str
    better: Better
    needs: tuple[str, ...]
    fn: Callable[..., MetricResult]


METRICS: dict[str, Metric] = {}


def metric(id: str, *, better: Better, needs: Sequence[str] = ()) -> Callable:
    """Register `fn(data, combos, **opts) -> MetricResult` under `id`; duplicate ids fail."""
    if better not in ("higher", "lower"):
        raise ValueError(f"metric {id!r}: better must be 'higher' or 'lower', got {better!r}")

    def register(fn: Callable[..., MetricResult]) -> Callable[..., MetricResult]:
        if id in METRICS:
            raise ValueError(f"duplicate metric id {id!r}")
        METRICS[id] = Metric(id, better, tuple(needs), fn)
        return fn
    return register


def best_keys(values: Mapping[str, float | None], better: Better) -> set[str]:
    """Keys holding the best value (all of them on a tie); None never wins."""
    present = [v for v in values.values() if v is not None]
    if not present:
        return set()
    target = max(present) if better == "higher" else min(present)
    return {k for k, v in values.items() if v is not None and v == target}


def mark_best_cells(cells: Mapping[str, dict[str, Any]], better: Better, key: str) -> None:
    """Set `best` on dict cells keyed by combo, comparing `cell[key]`."""
    winners = best_keys({k: c[key] for k, c in cells.items()}, better)
    for combo, cell in cells.items():
        cell["best"] = combo in winners


def mark_best(rows: Sequence[Row], better: Better) -> None:
    """Set `best` on rows; each (item, session) group is ranked across combos on its own."""
    groups: dict[tuple[str | None, str | None], dict[str, Row]] = {}
    for row in rows:
        groups.setdefault((row.item, row.session), {})[row.combo] = row
    for group in groups.values():
        winners = best_keys({combo: None if r.na else r.value for combo, r in group.items()},
                            better)
        for combo, row in group.items():
            row.best = combo in winners


def na_rows(metric_id: str, combos: Sequence[str], reason: str) -> list[Row]:
    return [Row(metric_id, combo, na={"reason": reason}) for combo in combos]


def run_metric(metric_id: str, data: Any, combos: Sequence[str], **opts: Any) -> MetricResult:
    """Run a registered metric. `data.unmet(need)` returns a reason string, or None when met."""
    spec = METRICS[metric_id]
    for need in spec.needs:
        reason = data.unmet(need)
        if reason:
            return MetricResult(na_rows(metric_id, combos, reason))
    result = spec.fn(data, combos, **opts)
    mark_best(result.rows, spec.better)
    return result
