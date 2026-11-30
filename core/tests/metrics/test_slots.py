"""Slot presence on fixed volleys, using the engine's MITI merge."""
import pytest
from onolys_engine import RoleTurn, TranscriptTurn, build_volleys, segment_params

from onolys_eval.metrics.slots import per_code_scores, positive_slots, volley_ids
from onolys_eval.summary.gold_view import LineLabel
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
