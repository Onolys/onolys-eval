"""Report-facing metrics served as registry rows."""
import pytest
from helpers.session_inputs import ZERO, human, run

from onolys_eval.gold import GLOBAL_IDS
from onolys_eval.metrics import report_metrics  # noqa: F401  (registers the metrics)
from onolys_eval.metrics.agreement import SessionInput, compute_metrics


def _data(sessions, keys):
    from types import SimpleNamespace
    return SimpleNamespace(keys=keys, sessions=sessions, metrics=compute_metrics(sessions, keys))


def test_globals_exact_averages_repeats_then_sessions_and_marks_best():
    from onolys_eval.metrics.registry import run_metric
    exact = run()
    off_one = run(globals_=dict.fromkeys(GLOBAL_IDS, 4))
    # Repeat means equal the human, but none of those repeats match exactly.
    off_either_side = [run(globals_=dict.fromkeys(GLOBAL_IDS, n)) for n in (2, 4)]
    sessions = [
        SessionInput("s1", human(), {"a": [exact, off_one, off_one], "b": off_either_side}),
        SessionInput("s2", human(), {"a": [exact], "b": [off_one]}),
    ]
    data = _data(sessions, ["a", "b"])
    rows = {r.combo: r for r in run_metric("globals_exact", data, data.keys).rows}
    assert rows["a"].value == pytest.approx((1 / 3 + 1) / 2)
    assert rows["a"].n == 2 and rows["a"].repeats == 3 and rows["a"].best
    assert rows["b"].value == 0 and not rows["b"].best


def test_globals_exact_compares_each_labeled_rating():
    from onolys_eval.metrics.registry import run_metric
    data = _data([SessionInput("s1", human(globals_={"cct": 3, "sst": 3}),
                               {"a": [run(globals_={"cct": 3, "sst": 4})]})], ["a"])
    (row,) = run_metric("globals_exact", data, data.keys).rows
    assert row.value == .5 and row.n == 1


@pytest.mark.parametrize("sessions,reason", [
    ([SessionInput("s1", human(globals_={}), {"a": [run()]})], "not labeled in this dataset"),
    ([SessionInput("s1", human(), {"a": []})], "no paired sessions"),
    ([], "not labeled in this dataset"),
])
def test_globals_exact_unavailable_cases(sessions, reason):
    from onolys_eval.metrics.registry import run_metric
    data = _data(sessions, ["a"])
    (row,) = run_metric("globals_exact", data, data.keys).rows
    assert row.value is None and row.na == {"reason": reason}
    assert row.n == 0 and row.repeats == 0 and not row.best


def test_paired_human():
    from onolys_eval.metrics.report_metrics import paired_human
    h = human({**ZERO, "question": 10})
    sessions = [SessionInput("s1", h, {"a": [run({"question": 12})]})]
    data = _data(sessions, ["a"])
    assert paired_human(data.metrics, "question")["value"] == pytest.approx(10.0)
