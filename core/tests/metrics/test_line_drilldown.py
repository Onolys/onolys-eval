"""Confusion-cell session lookup, per-turn lanes and popup entries (pure)."""
from types import SimpleNamespace

from onolys_eval.metrics.line_drilldown import session_lanes, turn_lane
from onolys_eval.metrics.lines import NO_LINE_OUTPUT, no_line_output
from onolys_eval.summary.gold_view import GoldProjection, LineLabel
from onolys_eval.summary.projections import ParsedRun, TurnView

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


def test_no_line_output_rule():
    assert no_line_output([run({}, has_lines=False)])
    assert not no_line_output([run({})])
    assert no_line_output([run({})], "oneshot-single")
    assert not no_line_output([run({})], "miti")


def test_lanes_flag_disagreement_and_missing_line_output():
    h = human({"t1": ["question"], "t3": ["sr"]})
    runs = {"A": [run({"t1": ["question"], "t3": ["cr"]})], "B": [run({}, has_lines=False)]}
    lanes, disagreement = session_lanes(h, runs, {"A": "miti", "B": "miti"}, ["A", "B"], turns(4))
    assert lanes["human"] == {"t1": ["question"], "t3": ["sr"]}
    assert lanes["A"] == {"missing": None, "n": 1, "repeats": 1,
                          "turns": {"t1": [["question"]], "t2": [[]], "t3": [["cr"]], "t4": [[]]}}
    assert lanes["B"] == {"missing": NO_LINE_OUTPUT, "n": 1, "repeats": 1, "turns": {}}
    assert disagreement == {"t1": False, "t2": False, "t3": True, "t4": False}


def test_turn_lane_reports_codes_and_agreement_or_missing():
    row = LineLabel("t1", ("question",), None)
    runs = [run({"t1": ["question"]}), run({"t1": ["sr"]})]
    assert turn_lane(row, COUNTS, runs, "miti", "t1") == {
        "missing": None, "codes": [["question"], ["sr"]], "agree": {"k": 1, "r": 2}}
    assert turn_lane(row, COUNTS, runs, "oneshot-single", "t1") == {
        "missing": NO_LINE_OUTPUT, "codes": [], "agree": None}
    assert turn_lane(None, COUNTS, runs, "miti", "t1")["agree"] is None
