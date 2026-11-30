"""Confusion-cell session lookup, per-turn lanes and popup entries (pure)."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from onolys_eval.constants import EVALUATION_IDS, LINE_EVALUATIONS
from onolys_eval.metrics.line_drilldown import session_lanes, turn_lane
from onolys_eval.metrics.lines import NO_LINE_OUTPUT, no_line_output
from onolys_eval.summary.gold_view import GoldProjection, LineLabel
from onolys_eval.summary.projections import Instance, ParsedRun, TurnView

COUNTS = {"question": 1, "sr": 1, "cr": 1}


def turns(n):  # odd turns are clinician
    return tuple(TurnView(f"t{i}", "A" if i % 2 else "B", bool(i % 2), f"x{i}", None, None)
                 for i in range(1, n + 1))


def human(rows):
    return GoldProjection(None, dict(COUNTS), {}, None, None if rows is None else tuple(
        LineLabel(t, tuple(c), None) for t, c in rows.items()))


def run(rows, has_lines=True):
    return ParsedRun("miti", "ok", None, turn_codes={t: frozenset(c) for t, c in rows.items()},
                     has_lines=has_lines)


def data(sessions, keys):
    return SimpleNamespace(sessions=sessions, line_sessions=sessions, keys=keys)


@pytest.mark.parametrize("evaluation", ["miti-parts", "miti-jev"])
def test_line_evaluation_is_registered(evaluation):
    assert evaluation in EVALUATION_IDS
    assert evaluation in LINE_EVALUATIONS


def test_no_line_output_rule():
    assert no_line_output([run({}, has_lines=False)])
    assert not no_line_output([run({})])
    assert no_line_output([run({})], "oneshot-single")
    assert no_line_output([run({})], "oneshot-split")
    assert not no_line_output([run({})], "miti")
    assert not no_line_output([run({})], "miti-parts")
    assert not no_line_output([run({})], "miti-jev")
    assert no_line_output([run({}, has_lines=False)], "miti-parts")


def test_lanes_flag_disagreement_and_missing_line_output():
    h = human({"t1": ["question"], "t3": ["sr"]})
    runs = {"A": [run({"t1": ["question"], "t3": ["cr"]})], "B": [run({}, has_lines=False)]}
    lanes, disagreement = session_lanes(h, runs, {"A": "miti", "B": "miti"}, ["A", "B"], turns(4))
    assert lanes["human"] == {"t1": ["question"], "t3": ["sr"]}
    assert lanes["A"] == {"missing": None, "n": 1, "repeats": 1,
                          "turns": {"t1": [["question"]], "t2": [[]], "t3": [["cr"]], "t4": [[]]},
                          "reasons": {f"t{i}": [[]] for i in range(1, 5)}, "supports_reasons": True}
    assert lanes["B"] == {"missing": NO_LINE_OUTPUT, "n": 1, "repeats": 1, "turns": {},
                          "reasons": {}, "supports_reasons": True}
    assert disagreement == {"t1": False, "t2": False, "t3": True, "t4": False}


def test_lanes_group_reasons_in_repeat_order_and_verify_quotes():
    h = human({"t1": ["question"], "t3": ["sr"]})
    first = replace(run({"t1": ["question", "cr"]}), instances=(
        Instance(0, "question", "t1", "x1"), Instance(1, "cr", "t1", "x3"),
        Instance(2, "question", "unknown", "x1")),
        rationales={0: "First question", 1: "", 2: "Unknown turn"})
    second = replace(run({"t1": ["sr"], "t3": ["sr"]}), instances=(
        Instance(0, "sr", "t1", "x"), Instance(1, "sr", "t3", "x3")),
        rationales={0: "Second reflection", 1: ""})
    lanes, _ = session_lanes(h, {"A": [first, second]}, {"A": "miti"}, ["A"], turns(3))
    assert lanes["A"]["reasons"] == {
        "t1": [
            [{"code": "question", "quote": "x1", "rationale": "First question", "withheld": False},
             {"code": "cr", "quote": None, "rationale": "", "withheld": True}],
            [{"code": "sr", "quote": "x", "rationale": "Second reflection", "withheld": False}],
        ],
        "t2": [[], []],
        "t3": [[], [{"code": "sr", "quote": "x3", "rationale": "", "withheld": True}]],
    }


@pytest.mark.parametrize("evaluation", ["miti-parts", "miti-jev"])
def test_lanes_return_only_verified_quotes_for_evaluations_without_reasons(evaluation):
    quote_run = replace(run({"t1": ["question", "sr"]}), engine=evaluation, instances=(
        Instance(0, "question", "t1", "x1"), Instance(1, "sr", "t1", "x2")),
        rationales={0: "Do not include this reason", 1: ""})
    lanes, _ = session_lanes(human({"t1": ["question"]}), {"A": [quote_run]},
                             {"A": evaluation}, ["A"], turns(2))
    assert lanes["A"]["supports_reasons"] is False
    assert lanes["A"]["missing"] is None
    assert lanes["A"]["turns"] == {"t1": [["question", "sr"]], "t2": [[]]}
    assert lanes["A"]["reasons"]["t1"] == [[
        {"code": "question", "quote": "x1"}, {"code": "sr", "quote": None},
    ]]


def test_turn_lane_reports_codes_and_agreement_or_missing():
    row = LineLabel("t1", ("question",), None)
    runs = [run({"t1": ["question"]}), run({"t1": ["sr"]})]
    assert turn_lane(row, COUNTS, runs, "miti", "t1") == {
        "missing": None, "codes": [["question"], ["sr"]], "agree": {"k": 1, "r": 2}}
    assert turn_lane(row, COUNTS, runs, "oneshot-single", "t1") == {
        "missing": NO_LINE_OUTPUT, "codes": [], "agree": None}
    assert turn_lane(None, COUNTS, runs, "miti", "t1")["agree"] is None
