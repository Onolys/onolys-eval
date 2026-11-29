"""Line drill-downs over one eval run: which sessions fall in a confusion cell, and the per-turn
lanes (human vs each combo) with disagreement. Pure: reads a CompareData, no I/O."""
from collections.abc import Mapping, Sequence
from typing import Any

from ..summary.projections import ParsedRun, TurnView
from .lines import (
    NO_LINE_OUTPUT,
    aligned,
    confusion_cell,
    line_cohort,
    no_line_output,
    turn_agreement,
)

MULTI = "multi"


def confusion_cell_sessions(data, combo: str, code: str, metric: str) -> list[str]:
    """Session ids with at least one aligned line in the (human `code`, combo `metric`) cell.

    `multi` on both sides asks for the aggregate multi bucket. Empty when the combo has no line
    output on the paired cohort."""
    codes, active, paired = line_cohort(data)
    labeled = [s for s in paired if s.human.utterance_codes is not None]
    if combo not in active or no_line_output(
            [r for s in labeled for r in s.runs.get(combo, ())]):
        return []
    universe = frozenset(codes)

    def in_cell(human, run, turn_id) -> bool:
        cell = confusion_cell(human, run.turn_codes.get(turn_id, frozenset()) & universe)
        return cell is None if code == metric == MULTI else cell == (code, metric)

    return [session.session_id for session in labeled
            if any(in_cell(human, run, turn_id)
                   for turn_id, human in aligned(session, universe)
                   for run in session.runs.get(combo, ()))]


def session_lanes(human, runs_of: Mapping[str, Sequence[ParsedRun]], engines: Mapping[str, str],
                  keys: Sequence[str], turns: Sequence[TurnView]):
    """Per-turn code lanes for the human and each combo, plus per-turn disagreement flags."""
    universe = set(human.counts)
    clinician = {t.id for t in turns if t.is_clinician}
    rows = {row.turn_id: row for row in human.utterance_codes or () if row.turn_id in clinician}
    lanes: dict[str, Any] = {"human": {tid: sorted(set(row.codes) & universe)
                                       for tid, row in rows.items()}}
    disagreement = dict.fromkeys((t.id for t in turns), False)
    for key in keys:
        runs = runs_of.get(key, ())
        missing = no_line_output(runs, engines[key])
        lane: dict[str, Any] = {"missing": NO_LINE_OUTPUT if missing else None,
                                "n": int(bool(runs)), "repeats": len(runs), "turns": {}}
        if not missing:
            for t in turns:
                sets = [sorted(r.turn_codes.get(t.id, frozenset()) & universe) for r in runs]
                lane["turns"][t.id] = sets
                if t.id in rows and any(set(x) != set(rows[t.id].codes) & universe for x in sets):
                    disagreement[t.id] = True
        lanes[key] = lane
    return lanes, disagreement


def turn_lane(human_row, human_counts, runs: Sequence[ParsedRun], engine: str,
              turn_id: str) -> dict[str, Any]:
    """One combo's popup entry for a turn: its code sets per repeat and `agree k of r`."""
    missing = no_line_output(runs, engine)
    counts = list(human_counts)
    return {"missing": NO_LINE_OUTPUT if missing else None,
            "codes": [] if missing else [
                sorted(r.turn_codes.get(turn_id, frozenset()) & set(counts)) for r in runs],
            "agree": turn_agreement(human_row.codes, runs, turn_id, counts)
            if human_row and not missing else None}
