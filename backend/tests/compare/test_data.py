"""Report rows computed from a selection of eval runs."""
from unittest.mock import Mock

from onolys_eval.metrics import report_metrics  # noqa: F401  (registers the metrics)
from onolys_eval.metrics.agreement import SessionInput
from onolys_eval.metrics.lines import LineSession
from onolys_eval.metrics.registry import run_metric
from onolys_eval.summary.gold_view import GoldProjection, LineLabel
from onolys_eval.summary.projections import ParsedRun, TurnView

from onolys_eval_backend.compare.data import CompareData
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection


def test_slot_rows_use_the_paired_cohort_and_opaque_run_ids():
    keys = ["01KHXQ5Z9TWVM672AP3YG04RCD", "01KHXQ6DTCE92BP1EYQ7KS8NVJ"]
    turns = [
        TurnView("t1", "A", True, "What has helped?", None, None),
        TurnView("t2", "B", False, "My friends kept me going.", None, None),
        TurnView("t3", "A", True, "What else could help?", None, None),
    ]
    gold = GoldProjection(None, {"question": 1}, {}, None,
                          (LineLabel("t1", ("question",), None),))
    match = ParsedRun("miti", "ok", None, has_lines=True,
                      turn_codes={"t1": frozenset({"question"})})
    miss = ParsedRun("miti", "ok", None, has_lines=True)
    paired = {keys[0]: [match], keys[1]: [miss]}
    unpaired = {keys[0]: [miss]}
    data = CompareData(
        loader=Mock(spec=CompareLoader),
        projection=CompareProjection({}, {}, (), ()),
        combos=[],
        keys=keys,
        sessions=[SessionInput("paired", gold, paired), SessionInput("unpaired", gold, unpaired)],
        line_sessions=[LineSession("paired", gold, turns, paired),
                       LineSession("unpaired", gold, turns, unpaired)],
        metrics=None,
        ops={},
        common={},
    )

    result = data.slot_result
    assert data.slot_result is result
    for metric in ("slot_accuracy", "slot_macro_f1", "slot_detail"):
        rows = run_metric(metric, data, keys).rows
        assert [(r.combo, r.value, r.n, r.repeats, r.best) for r in rows] == [
            (keys[0], 1.0, 1, 1, True), (keys[1], 0.0, 1, 1, False),
        ]

    slot_rows = run_metric("slot_detail", data, keys).rows
    line_rows = run_metric("line_detail", data, keys).rows
    assert slot_rows[0].extra == {
        "per_code": {"question": {"p": 1.0, "r": 1.0, "f1": 1.0}},
        "macro_f1": 1.0,
        "aligned": 1,
        "skipped_volleys": 1,
        "lane": None,
        "codes_labeled": ["question"],
        "missing": None,
    }
    for slot, line in zip(slot_rows, line_rows, strict=True):
        assert slot.extra["per_code"] == line.extra["per_code"]
