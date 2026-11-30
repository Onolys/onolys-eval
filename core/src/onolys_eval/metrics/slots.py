"""Slot presence on fixed MITI volleys, shared by gold labels and model repeats."""
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field
from statistics import mean

from onolys_engine import (
    Instance,
    RoleTurn,
    TranscriptTurn,
    build_volleys,
    merge_codes,
    segment_params,
)

from ..constants import DEFAULT_EVALUATION
from ..summary.projections import ParsedRun, TurnView
from .formulas import precision_recall_f1
from .lines import MISSING_HUMAN, NO_HUMAN_LINE_LABELS, NO_LINE_OUTPUT, LineSession, no_line_output

type Slot = tuple[str, str]  # (volley_id, code)
type PerCodeScores = dict[str, dict[str, float | None]]

_SEGMENT_PARAMS = segment_params(DEFAULT_EVALUATION)


def volley_ids(turns: Sequence[TurnView]) -> dict[str, str]:
    """Map in-span clinician turns to the engine's pre-coding volleys in transcript order."""
    role_turns = [
        RoleTurn(
            TranscriptTurn(id=t.id, speaker=t.speaker, text=t.text,
                           start_ms=t.start_ms, end_ms=t.end_ms),
            role="subject" if t.is_clinician else "other",
        )
        for t in turns
    ]
    return {t.id: v.id for v in build_volleys(role_turns, _SEGMENT_PARAMS) for t in v.turns}


def positive_slots(volley_by_turn: Mapping[str, str], turn_codes: Mapping[str, Collection[str]],
                   universe: Set[str]) -> set[Slot]:
    """Return counted slots after masking codes and applying the engine's volley rules."""
    # The volley merge uses turn order and ignores offsets. Gold rows only carry turn IDs.
    candidates = [
        Instance(id=f"{turn_id}:{code}", volley_id=volley_id, turn_id=turn_id,
                 start=0, end=0, quote="", code=code, counted=True, rationale="")
        for turn_id, volley_id in volley_by_turn.items()
        for code in sorted(set(turn_codes.get(turn_id, ())) & universe)
    ]
    return {(i.volley_id, i.code) for i in merge_codes(candidates)
            if i.counted and i.code is not None}


def per_code_scores(human: Set[Slot], predicted: Set[Slot],
                    codes_labeled: Sequence[str]) -> PerCodeScores:
    """Score each labeled code by matching positive slots in the same volley."""
    gold_counts = Counter(code for _, code in human)
    predicted_counts = Counter(code for _, code in predicted)
    matches = Counter(code for _, code in human & predicted)
    return {
        code: precision_recall_f1(matches[code], predicted_counts[code] - matches[code],
                                 gold_counts[code] - matches[code])
        for code in codes_labeled
    }


@dataclass
class ComboSlots:
    lane: str | None = None
    accuracy_sessions: int = 0
    accuracy_repeats: int = 0
    macro_f1_sessions: int = 0
    macro_f1_repeats: int = 0
    aligned: int = 0
    skipped_volleys: int = 0
    per_code: PerCodeScores = field(default_factory=dict)
    macro_f1: float | None = None
    slot_accuracy: float | None = None


@dataclass
class SlotMetrics:
    codes_labeled: tuple[str, ...] = ()
    missing: str | None = None
    combos: dict[str, ComboSlots] = field(default_factory=dict)


@dataclass(frozen=True)
class _AlignedSlots:
    volley_by_turn: Mapping[str, str]
    human: Set[Slot]
    aligned: int
    skipped: int


@dataclass(frozen=True)
class _Scores:
    per_code: PerCodeScores
    macro_f1: float | None
    accuracy: float | None


def _align_session(session: LineSession, universe: Set[str]) -> _AlignedSlots:
    gold = {row.turn_id: row.codes for row in session.human.utterance_codes or ()}
    fixed_volleys = volley_ids(session.turns)
    skipped = {volley_id for turn_id, volley_id in fixed_volleys.items() if turn_id not in gold}
    aligned = {turn_id: volley_id for turn_id, volley_id in fixed_volleys.items()
               if volley_id not in skipped}
    return _AlignedSlots(aligned, positive_slots(aligned, gold, universe),
                         len(set(aligned.values())), len(skipped))


def _mean_defined(values: Iterable[float | None]) -> float | None:
    defined = [value for value in values if value is not None]
    return mean(defined) if defined else None


def _score_repeat(alignment: _AlignedSlots, run: ParsedRun, universe: Set[str],
                  codes_labeled: Sequence[str]) -> _Scores:
    predicted = positive_slots(alignment.volley_by_turn, run.turn_codes, universe)
    per_code = per_code_scores(alignment.human, predicted, codes_labeled)
    mismatched = {volley_id for volley_id, _ in alignment.human ^ predicted}
    accuracy = ((alignment.aligned - len(mismatched)) / alignment.aligned
                if alignment.aligned else None)
    return _Scores(per_code, _mean_defined(scores["f1"] for scores in per_code.values()), accuracy)


def _average_scores(scores: Sequence[_Scores], codes_labeled: Sequence[str]) -> _Scores:
    per_code = {
        code: {metric: _mean_defined(score.per_code[code][metric] for score in scores)
               for metric in ("p", "r", "f1")}
        for code in codes_labeled
    }
    return _Scores(per_code, _mean_defined(score.macro_f1 for score in scores),
                   _mean_defined(score.accuracy for score in scores))


def compute_slot_metrics(sessions: Sequence[LineSession], combos: Sequence[str],
                         codes_labeled: Sequence[str]) -> SlotMetrics:
    """Score each repeat on complete volleys and give each session equal weight."""
    out = SlotMetrics(codes_labeled=tuple(codes_labeled))
    labeled = [session for session in sessions if session.human.utterance_codes is not None]
    if not labeled:
        out.missing = MISSING_HUMAN
        return out

    universe = frozenset(codes_labeled)
    aligned_sessions = [(session, _align_session(session, universe)) for session in labeled]
    for combo in combos:
        sessions_and_runs = [
            (alignment, [run for run in session.runs.get(combo, ()) if run.status == "ok"])
            for session, alignment in aligned_sessions
        ]
        if no_line_output([run for _, runs in sessions_and_runs for run in runs]):
            out.combos[combo] = ComboSlots(lane=NO_LINE_OUTPUT)
            continue

        with_runs = [(alignment, runs) for alignment, runs in sessions_and_runs if runs]
        session_scores = []
        accuracy_repeats = []
        macro_f1_repeats = []
        for alignment, runs in with_runs:
            repeat_scores = [_score_repeat(alignment, run, universe, codes_labeled) for run in runs]
            session_scores.append(_average_scores(repeat_scores, codes_labeled))
            accuracy_repeats.append(sum(score.accuracy is not None for score in repeat_scores))
            macro_f1_repeats.append(sum(score.macro_f1 is not None for score in repeat_scores))
        scores = _average_scores(session_scores, codes_labeled)
        out.combos[combo] = ComboSlots(
            accuracy_sessions=sum(count > 0 for count in accuracy_repeats),
            accuracy_repeats=max(accuracy_repeats, default=0),
            macro_f1_sessions=sum(count > 0 for count in macro_f1_repeats),
            macro_f1_repeats=max(macro_f1_repeats, default=0),
            aligned=sum(alignment.aligned for alignment, _ in with_runs),
            skipped_volleys=sum(alignment.skipped for alignment, _ in with_runs),
            per_code=scores.per_code,
            macro_f1=scores.macro_f1,
            slot_accuracy=scores.accuracy,
        )
    return out


def slot_na_reason(result: SlotMetrics, combo: ComboSlots | None) -> str:
    """Explain why a slot metric could not give a score."""
    if result.missing:
        return NO_HUMAN_LINE_LABELS
    if combo is not None:
        if combo.lane:
            return combo.lane
        if combo.aligned:
            return "no positive slots"
    return "no aligned volleys"
