"""Slot presence on fixed MITI volleys, shared by gold labels and model repeats."""
from collections import Counter
from collections.abc import Collection, Mapping, Sequence, Set

from onolys_engine import (
    Instance,
    RoleTurn,
    TranscriptTurn,
    build_volleys,
    merge_codes,
    segment_params,
)

from ..constants import DEFAULT_EVALUATION
from ..summary.projections import TurnView
from .formulas import precision_recall_f1

type Slot = tuple[str, str]  # (volley_id, code)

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
                    codes_labeled: Sequence[str]) -> dict[str, dict[str, float | None]]:
    """Score each labeled code by matching positive slots in the same volley."""
    gold_counts = Counter(code for _, code in human)
    predicted_counts = Counter(code for _, code in predicted)
    matches = Counter(code for _, code in human & predicted)
    return {
        code: precision_recall_f1(matches[code], predicted_counts[code] - matches[code],
                                 gold_counts[code] - matches[code])
        for code in codes_labeled
    }
