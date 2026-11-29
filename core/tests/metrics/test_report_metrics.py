"""Report-facing metrics served as registry rows."""
import pytest
from helpers.session_inputs import ZERO, human, run

from onolys_eval.gold import GLOBAL_IDS
from onolys_eval.metrics import report_metrics  # noqa: F401  (registers the metrics)
from onolys_eval.metrics.agreement import SessionInput, compute_metrics


def _data(sessions, keys):
    from types import SimpleNamespace
    return SimpleNamespace(keys=keys, sessions=sessions, metrics=compute_metrics(sessions, keys))


def test_globals_within_1_rows_session_balanced_best_and_reasons():
    from onolys_eval.metrics.registry import run_metric
    sessions = [SessionInput("s1", human(), {"a": [run()], "b": [run(globals_=dict.fromkeys(GLOBAL_IDS, 5))]})]
    data = _data(sessions, ["a", "b"])
    rows = {r.combo: r for r in run_metric("globals_within_1", data, data.keys).rows}
    assert rows["a"].value == 1.0 and rows["a"].best and rows["a"].n == 1
    assert rows["b"].value == 0.0 and not rows["b"].best
    unlabeled = _data([SessionInput("s1", human(globals_={}), {"a": [run()]})], ["a"])
    (row,) = run_metric("globals_within_1", unlabeled, ["a"]).rows
    assert row.value is None and row.na == {"reason": "not labeled in this dataset"}


def test_count_bias_pct_and_paired_human():
    from onolys_eval.metrics.report_metrics import count_bias_pct, paired_human
    h = human({**ZERO, "question": 10})
    sessions = [SessionInput("s1", h, {"a": [run({"question": 12})]})]
    data = _data(sessions, ["a"])
    bias = count_bias_pct(data)
    assert bias["question"]["a"]["value"] == pytest.approx(20.0)
    assert bias["sr"]["a"]["na"] == {"reason": "human count is zero"}
    assert paired_human(data.metrics, "question")["value"] == pytest.approx(10.0)
