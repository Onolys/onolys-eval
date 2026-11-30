"""Line drill-downs over one eval run: which sessions fall in a confusion cell, and the per-turn
lanes (human vs each combo) with disagreement. Pure: reads a CompareData, no I/O."""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from ..constants import EVALUATIONS_WITHOUT_REASONS
from ..summary.projections import Instance, ParsedRun, TurnView
from .lines import (
    NO_LINE_OUTPUT,
    no_line_output,
    turn_agreement,
)

NO_RESULT = "no result"


def _missing_reason(runs: Sequence[ParsedRun], engine: str) -> str | None:
    if not runs:
        return NO_RESULT
    return NO_LINE_OUTPUT if no_line_output(runs, engine) else None


def instance_snippet(run: ParsedRun, instance: Instance, turn: TurnView | None) -> dict[str, Any]:
    """Return the saved reason and any quote present in the instance's transcript turn."""
    verified = turn is not None and instance.quote in turn.text
    quote_only = run.engine in EVALUATIONS_WITHOUT_REASONS
    rationale = "" if quote_only else run.rationales[instance.ref]
    return {"quote": instance.quote if verified else None, "quote_verified": verified,
            "rationale": rationale, "withheld": not quote_only and rationale == ""}


def _repeat_reasons(run: ParsedRun, turns: Mapping[str, TurnView],
                    quote_only: bool) -> dict[str, list[dict[str, Any]]]:
    by_turn: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for instance in run.instances:
        turn = turns.get(instance.turn_id)
        if turn is None:
            continue
        snippet = instance_snippet(run, instance, turn)
        entry = {"code": instance.code, "quote": snippet["quote"]}
        if not quote_only:
            entry.update(rationale=snippet["rationale"], withheld=snippet["withheld"])
        by_turn[turn.id].append(entry)
    return by_turn


def session_lanes(human, runs_of: Mapping[str, Sequence[ParsedRun]], engines: Mapping[str, str],
                  keys: Sequence[str], turns: Sequence[TurnView]):
    """Per-turn code lanes, model reasons by repeat and per-turn disagreement flags."""
    universe = set(human.counts)
    turns_by_id = {t.id: t for t in turns}
    clinician = {t.id for t in turns if t.is_clinician}
    rows = {row.turn_id: row for row in human.utterance_codes or () if row.turn_id in clinician}
    lanes: dict[str, Any] = {"human": {tid: sorted(set(row.codes) & universe)
                                       for tid, row in rows.items()}}
    disagreement = dict.fromkeys((t.id for t in turns), False)
    for key in keys:
        runs = runs_of.get(key, ())
        engine = engines[key]
        missing = _missing_reason(runs, engine)
        quote_only = engine in EVALUATIONS_WITHOUT_REASONS
        lane: dict[str, Any] = {"missing": missing,
                                "n": int(bool(runs)), "repeats": len(runs), "turns": {},
                                "reasons": {}, "supports_reasons": not quote_only}
        # Project saved quotes even when this evaluation is excluded from line scoring.
        if missing is None or (quote_only and runs and not no_line_output(runs)):
            by_repeat = [_repeat_reasons(r, turns_by_id, quote_only) for r in runs]
            lane["reasons"] = {tid: [reasons.get(tid, []) for reasons in by_repeat]
                               for tid in turns_by_id}
        if missing is None:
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
    missing = _missing_reason(runs, engine)
    counts = list(human_counts)
    return {"missing": missing,
            "codes": [] if missing else [
                sorted(r.turn_codes.get(turn_id, frozenset()) & set(counts)) for r in runs],
            "agree": turn_agreement(human_row.codes, runs, turn_id, counts)
            if human_row and not missing else None}
