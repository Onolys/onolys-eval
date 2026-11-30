"""Metric registry: registration, best marking, n/a rows and the formulas seam."""
import pytest

from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
from onolys_eval.metrics import registry, report_metrics  # noqa: F401  (registers the metrics)
from onolys_eval.metrics.formulas import SUMMARY_FORMULAS, compute_summaries
from onolys_eval.metrics.registry import (
    MetricResult,
    Row,
    best_keys,
    mark_best,
    mark_best_cells,
    metric,
    run_metric,
)


@pytest.fixture(autouse=True)
def registered_metrics(monkeypatch):
    """Keep built-in registrations available and isolate test registrations."""
    registered = registry.METRICS
    monkeypatch.setattr(registry, "METRICS", {})
    return registered


class Data:
    """Stand-in for CompareData: `unmet` maps a need to its reason or None."""
    def __init__(self, unmet=None):
        self._unmet = unmet or {}

    def unmet(self, need):
        return self._unmet.get(need)


def test_register_and_lookup():
    @metric("acc", better="higher", needs=("human_lines",))
    def acc(data, combos, **opts):
        return MetricResult([])

    spec = registry.METRICS["acc"]
    assert (spec.id, spec.better, spec.needs, spec.fn) == ("acc", "higher", ("human_lines",), acc)


def test_slot_metrics_register_higher_as_better(registered_metrics):
    assert {
        name: spec.better for name, spec in registered_metrics.items() if name.startswith("slot_")
    } == {"slot_accuracy": "higher", "slot_macro_f1": "higher", "slot_detail": "higher"}


def test_duplicate_id_rejected():
    @metric("acc", better="higher")
    def first(data, combos):
        return MetricResult([])

    with pytest.raises(ValueError, match="duplicate metric id 'acc'"):
        @metric("acc", better="lower")
        def second(data, combos):
            return MetricResult([])
    assert registry.METRICS["acc"].fn is first


def test_better_must_be_higher_or_lower():
    with pytest.raises(ValueError, match="better"):
        metric("x", better="bigger")


@pytest.mark.parametrize("better,winners", [("higher", {"b"}), ("lower", {"a"})])
def test_best_keys_direction(better, winners):
    assert best_keys({"a": 1.0, "b": 3.0, "c": 2.0}, better) == winners


@pytest.mark.parametrize("better", ["higher", "lower"])
def test_best_keys_ties_all_win_and_none_never_does(better):
    assert best_keys({"a": 2.0, "b": 2.0, "c": None}, better) == {"a", "b"}
    assert best_keys({"a": None, "b": None}, better) == set()
    assert best_keys({}, better) == set()


def test_mark_best_cells_sets_every_flag():
    cells = {"a": {"off": 2.0, "best": True}, "b": {"off": 1.0, "best": False},
             "c": {"off": None, "best": True}}
    mark_best_cells(cells, "lower", "off")
    assert {k: c["best"] for k, c in cells.items()} == {"a": False, "b": True, "c": False}


def test_mark_best_rows_per_item_and_skips_na():
    rows = [Row("m", "a", item="x", value=1), Row("m", "b", item="x", value=2),
            Row("m", "a", item="y", value=5), Row("m", "b", item="y", value=5),
            Row("m", "a", item="z", value=0, na={"reason": "n/a"}),
            Row("m", "b", item="z", value=9)]
    mark_best(rows, "higher")
    assert [(r.item, r.combo) for r in rows if r.best] == [
        ("x", "b"), ("y", "a"), ("y", "b"), ("z", "b")]


def test_run_metric_marks_best_from_better():
    @metric("cost", better="lower")
    def cost(data, combos, scale=1):
        return MetricResult([Row("cost", c, value=v * scale) for c, v in zip(combos, (3, 1, 1), strict=False)],
                            cohort={"paired": 2, "of": 3}, notes=["usd"])

    result = run_metric("cost", Data(), ["a", "b", "c"], scale=2)
    assert [(r.combo, r.value, r.best) for r in result.rows] == [
        ("a", 6, False), ("b", 2, True), ("c", 2, True)]
    assert result.cohort == {"paired": 2, "of": 3}
    assert result.notes == ["usd"]


def test_unmet_need_yields_na_rows_not_an_error():
    called = []

    @metric("lines", better="higher", needs=("human_counts", "human_lines"))
    def lines(data, combos):
        called.append(1)
        return MetricResult([])

    data = Data({"human_lines": "no human line labels"})
    result = run_metric("lines", data, ["a", "b"])
    assert not called
    assert [(r.metric, r.combo, r.value, r.best, r.na) for r in result.rows] == [
        ("lines", "a", None, False, {"reason": "no human line labels"}),
        ("lines", "b", None, False, {"reason": "no human line labels"})]


def test_met_needs_run_the_function():
    @metric("lines", better="higher", needs=("human_lines",))
    def lines(data, combos):
        return MetricResult([Row("lines", "a", value=1)])

    assert run_metric("lines", Data(), ["a"]).rows[0].value == 1


def test_unknown_metric_raises_key_error():
    with pytest.raises(KeyError):
        run_metric("nope", Data(), ["a"])


def test_formulas_seam_evaluates_protocol_summaries():
    counts = dict.fromkeys(COUNT_IDS, 0)
    globals_ = dict.fromkeys(GLOBAL_IDS, 3)
    out = compute_summaries(counts, globals_)
    assert set(out) == {key for key, _ in SUMMARY_FORMULAS}
    assert out["pct_cr"] is None  # undefined ratios stay null, never 0
    assert compute_summaries({**counts, "sr": 1, "cr": 3}, globals_)["pct_cr"] == 0.75
