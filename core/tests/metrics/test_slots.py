"""Slot presence on fixed volleys, using the engine's MITI merge."""
from types import SimpleNamespace

import pytest
from onolys_engine import RoleTurn, TranscriptTurn, build_volleys, segment_params

from onolys_eval.metrics import report_metrics  # noqa: F401  (registers the metrics)
from onolys_eval.metrics.lines import NO_LINE_OUTPUT, LineSession
from onolys_eval.metrics.registry import run_metric
from onolys_eval.metrics.slots import (
    compute_slot_metrics,
    per_code_scores,
    positive_slots,
    slot_na_reason,
    volley_ids,
)
from onolys_eval.summary.gold_view import GoldProjection, LineLabel
from onolys_eval.summary.projections import ParsedRun, TurnView


def test_volley_boundaries_match_engine_with_reply_and_facilitation():
    turns = [
        TurnView("t1", "A", True, "Would you like to try?", None, None),
        TurnView("t2", "B", False, "Yes.", None, None),
        TurnView("t3", "A", True, "We can start small.", None, None),
        TurnView("t4", "B", False, "Mm-hm.", None, None),
        TurnView("t5", "A", True, "You already have a plan.", None, None),
    ]
    role_turns = [
        RoleTurn(TranscriptTurn(id=t.id, speaker=t.speaker, text=t.text),
                 role="subject" if t.is_clinician else "other")
        for t in turns
    ]
    engine_volleys = build_volleys(role_turns, segment_params("miti"))
    actual = volley_ids(turns)
    assert actual == {t.id: v.id for v in engine_volleys for t in v.turns}
    assert actual["t1"] != actual["t3"]
    assert actual["t3"] == actual["t5"]
    assert "t2" not in actual and "t4" not in actual


@pytest.mark.parametrize(("first", "second", "winner"), [
    ("sr", "sr", "sr"),
    ("sr", "cr", "cr"),
    ("persuade", "persuade_permission", "persuade_permission"),
])
def test_each_volley_keeps_only_the_winning_slot(first, second, winner):
    slots = positive_slots({"t1": "v1", "t2": "v1"}, {"t1": {first}, "t2": {second}},
                           {first, second})
    assert slots == {("v1", winner)}


def test_masking_precedes_merge_and_ignores_turns_outside_the_map():
    slots = positive_slots(
        {"t1": "v1"},
        {"t1": {"sr", "cr"}, "client": {"question"}, "outside_span": {"question"}},
        {"sr", "question"},
    )
    assert slots == {("v1", "sr")}


def test_gold_and_equivalent_volley_and_parts_tags_score_the_same():
    fixed = {"t1": "v1", "t2": "v1", "t3": "v2"}
    labels = [LineLabel("t1", ("cr",), None), LineLabel("t2", ("question",), None)]
    gold_codes = {row.turn_id: row.codes for row in labels}
    volley_run = ParsedRun("miti", "ok", None, has_lines=True, turn_codes={
        "t1": frozenset({"cr"}), "t2": frozenset({"question"}),
    })
    parts_run = ParsedRun("miti-parts", "ok", None, has_lines=True, turn_codes={
        "t2": frozenset({"cr", "question"}),
    })
    universe = {"cr", "question", "gi"}
    human = positive_slots(fixed, gold_codes, universe)
    assert human == {("v1", "cr"), ("v1", "question")}
    for run in (volley_run, parts_run):
        predicted = positive_slots(fixed, run.turn_codes, universe)
        assert predicted == human
        assert per_code_scores(human, predicted, ["cr", "question", "gi"]) == {
            "cr": {"p": 1.0, "r": 1.0, "f1": 1.0},
            "question": {"p": 1.0, "r": 1.0, "f1": 1.0},
            "gi": {"p": None, "r": None, "f1": None},
        }


def test_per_code_scores_require_a_match_in_the_same_volley():
    human = {("v1", "sr"), ("v2", "sr"), ("v2", "cr")}
    predicted = {("v1", "sr"), ("v3", "sr"), ("v1", "question")}
    assert per_code_scores(human, predicted, ["sr", "cr", "question"]) == {
        "sr": {"p": 0.5, "r": 0.5, "f1": 0.5},
        "cr": {"p": None, "r": 0.0, "f1": 0.0},
        "question": {"p": 0.0, "r": None, "f1": 0.0},
    }


def _session(session_id, turns, gold, *runs):
    labels = None if gold is None else tuple(
        LineLabel(turn_id, tuple(codes), None) for turn_id, codes in gold.items()
    )
    human = GoldProjection(None, {}, {}, None, labels)
    return LineSession(session_id, human, turns, {"run-id": runs})


def _run(codes, *, has_lines=True):
    return ParsedRun(
        "miti-parts" if has_lines else "oneshot", "ok", None, has_lines=has_lines,
        turn_codes={turn_id: frozenset(tags) for turn_id, tags in codes.items()},
    )


def _slot_rows(result):
    data = SimpleNamespace(slot_result=result)
    return [run_metric(metric, data, ["run-id"]).rows[0]
            for metric in ("slot_accuracy", "slot_detail", "slot_macro_f1")]


def test_partial_volley_is_skipped_and_empty_sets_match():
    turns = [
        TurnView("t1", "A", True, "You feel ready.", None, None),
        TurnView("t2", "A", True, "And you have a plan.", None, None),
        TurnView("t3", "B", False, "I have been planning this all week.", None, None),
        TurnView("t4", "A", True, "I see.", None, None),
    ]
    session = _session(
        "s1", turns, {"t1": ("sr",), "t4": ()},
        _run({"t2": ("cr",), "t3": ("question",)}),
    )
    result = compute_slot_metrics([session], ["run-id"], ["sr", "cr", "question"])
    combo = result.combos["run-id"]
    assert combo.aligned == 1 and combo.skipped_volleys == 1
    assert combo.slot_accuracy == 1.0
    assert combo.macro_f1 is None
    assert combo.per_code["cr"] == {"p": None, "r": None, "f1": None}
    accuracy, detail, macro = _slot_rows(result)
    assert (accuracy.value, accuracy.n, accuracy.repeats, accuracy.na) == (1.0, 1, 1, None)
    assert (detail.value, detail.n, detail.repeats, detail.na) == (1.0, 1, 1, None)
    assert (macro.value, macro.n, macro.repeats) == (None, 0, 0)
    assert macro.na == {"reason": "no positive slots"}


def test_repeats_average_before_equally_weighted_sessions():
    turns = [
        TurnView("t1", "A", True, "What has helped?", None, None),
        TurnView("t2", "B", False, "My friends have kept me going.", None, None),
        TurnView("t3", "A", True, "What else could help?", None, None),
    ]
    gold = {"t1": ("question",), "t3": ("question",)}
    sessions = [
        _session("s1", turns, gold, _run(gold), _run({"t1": ("question",)})),
        _session("s2", turns[:1], {"t1": ("question",)}, _run({"t1": ("cr",)})),
        _session("s3", turns[:1], {}, _run({"t1": ("question",)})),
    ]
    combo = compute_slot_metrics(sessions, ["run-id"], ["question", "cr"]).combos["run-id"]
    assert combo.aligned == 3 and combo.skipped_volleys == 1
    assert combo.accuracy_repeats == combo.macro_f1_repeats == 2
    assert combo.slot_accuracy == pytest.approx(0.375)
    assert combo.macro_f1 == pytest.approx(5 / 12)
    assert combo.per_code["question"] == pytest.approx({"p": 1.0, "r": 0.375, "f1": 5 / 12})
    assert combo.per_code["cr"] == {"p": 0.0, "r": None, "f1": 0.0}


def test_slot_rows_count_only_sessions_and_repeats_that_contribute():
    turns = [TurnView("t1", "A", True, "What has helped?", None, None)]
    positive = {"t1": ("question",)}
    match = _run({})
    false_positive = _run(positive)
    sessions = [
        _session("mixed", turns, {"t1": ()}, match, false_positive),
        _session("empty", turns, {"t1": ()}, match, match, match),
        _session("unaligned", turns, {}, match, match, match, match),
        _session("positive", turns, positive, false_positive),
    ]
    result = compute_slot_metrics(sessions, ["run-id"], ["question"])
    accuracy, detail, macro = _slot_rows(result)

    assert (accuracy.value, accuracy.n, accuracy.repeats, accuracy.na) == (5 / 6, 3, 3, None)
    assert (detail.value, detail.n, detail.repeats, detail.na) == (5 / 6, 3, 3, None)
    assert (macro.value, macro.n, macro.repeats, macro.na) == (0.5, 2, 1, None)
    assert detail.extra["aligned"] == 3
    assert detail.extra["skipped_volleys"] == 1


def test_run_without_line_output_has_no_slot_scores():
    turns = [TurnView("t1", "A", True, "What has helped?", None, None)]
    gold = {"t1": ("question",)}
    session = _session("s1", turns, gold, _run(gold), _run({}, has_lines=False))
    result = compute_slot_metrics([session], ["run-id"], ["question"])
    combo = result.combos["run-id"]
    assert combo.lane == slot_na_reason(result, combo) == NO_LINE_OUTPUT
    assert combo.slot_accuracy is None and combo.macro_f1 is None
    assert combo.per_code == {}
    for row in _slot_rows(result):
        assert (row.value, row.n, row.repeats, row.na) == (None, 0, 0, {"reason": NO_LINE_OUTPUT})


def test_missing_human_labels_give_no_slot_scores():
    turns = [TurnView("t1", "A", True, "What has helped?", None, None)]
    session = _session("s1", turns, None, _run({}))
    result = compute_slot_metrics([session], ["run-id"], ["question"])
    assert result.missing == "human" and result.combos == {}
    assert slot_na_reason(result, None) == "no human line labels"
    for row in _slot_rows(result):
        assert (row.value, row.n, row.repeats) == (None, 0, 0)
        assert row.na == {"reason": "no human line labels"}


def test_gold_without_any_complete_volley_gives_no_slot_scores():
    turns = [TurnView("t1", "A", True, "What has helped?", None, None)]
    session = _session("s1", turns, {}, _run({}))
    result = compute_slot_metrics([session], ["run-id"], ["question"])
    combo = result.combos["run-id"]
    assert combo.aligned == 0 and combo.skipped_volleys == 1
    assert combo.slot_accuracy is None and combo.macro_f1 is None
    assert slot_na_reason(result, combo) == "no aligned volleys"
    for row in _slot_rows(result):
        assert (row.value, row.n, row.repeats) == (None, 0, 0)
        assert row.na == {"reason": "no aligned volleys"}
