"""Parse every evaluation's common saved report into a typed projection.

Only exact supported evaluation ids are accepted. Invalid scores fail closed without
rounding or defaults; counted instances and global reasons feed the drill-down views.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from onolys_engine import Tip
from pydantic import ValidationError

from ..adapters import report_scores
from ..constants import EVALUATION_IDS

REASON_UNKNOWN_ENGINE = "unknown_engine"
REASON_SCHEMA = "schema_mismatch"
REASON_NON_INTEGER_COUNT = "non_integer_count"
REASON_NULL_GLOBAL = "null_global"


class InvalidReportTip(ValueError):
    """A stored tip fails the engine report contract."""

    def __init__(self, run_id: str, index: int | None = None):
        context = "tips container" if index is None else f"tip[{index}]"
        super().__init__(f"Run {run_id} has an invalid {context}")


@dataclass(frozen=True)
class Evidence:
    turn_id: str
    quote: str


@dataclass(frozen=True)
class GlobalReason:
    reason: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class Instance:
    """One counted instance; `code` is the owning behaviour `item_id`. `ref` indexes
    `ParsedRun.rationales`."""
    ref: int
    code: str
    turn_id: str
    quote: str


@dataclass(frozen=True)
class ParsedRun:
    engine: str
    status: str  # "ok" | "unparseable"
    reason: str | None
    counts: Mapping[str, int] = field(default_factory=dict)
    globals: Mapping[str, int] = field(default_factory=dict)
    global_reasons: Mapping[str, GlobalReason] = field(default_factory=dict)
    instances: tuple[Instance, ...] = ()
    rationales: Mapping[int, str] = field(default_factory=dict)  # ref -> rationale ("" = withheld)
    turn_codes: Mapping[str, frozenset[str]] = field(default_factory=dict)
    has_lines: bool = False
    tips: tuple[Tip, ...] = ()


def _unparseable(engine: str, reason: str) -> ParsedRun:
    return ParsedRun(engine=engine, status="unparseable", reason=reason)


def _exact_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def parse_report(engine: str, report_doc: Mapping[str, Any], *, run_id: str) -> ParsedRun:
    """Read a saved report for an exact supported evaluation id."""
    if engine not in EVALUATION_IDS:
        return _unparseable(engine, REASON_UNKNOWN_ENGINE)
    try:
        return _parse_common(engine, report_doc["report"], run_id)
    except InvalidReportTip:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, ValidationError):
        return _unparseable(engine, REASON_SCHEMA)


def _scores(engine: str, scores) -> tuple[dict[str, int], dict[str, int]] | ParsedRun:
    counts = {}
    for key, value in scores.counts.items():
        exact = _exact_int(value)
        if exact is None or exact < 0:
            return _unparseable(engine, REASON_NON_INTEGER_COUNT)
        counts[key] = exact
    globals_ = {}
    for key, value in scores.globals.items():
        if value is None:
            return _unparseable(engine, REASON_NULL_GLOBAL)
        exact = _exact_int(value)
        if exact is None or not 1 <= exact <= 5:
            return _unparseable(engine, REASON_SCHEMA)
        globals_[key] = exact
    return counts, globals_


def _parse_common(engine: str, body: Mapping[str, Any], run_id: str) -> ParsedRun:
    stored_tips = body.get("tips", [])
    if not isinstance(stored_tips, list):
        raise InvalidReportTip(run_id)
    tips = []
    for index, tip in enumerate(stored_tips):
        try:
            tips.append(Tip.model_validate(tip))
        except ValidationError:
            raise InvalidReportTip(run_id, index) from None
    if any(g["onolys"]["score"] is None for g in body["globals"]):
        return ParsedRun(engine=engine, status="unparseable", reason=REASON_NULL_GLOBAL,
                         tips=tuple(tips))
    scores = report_scores(body)
    parsed = _scores(engine, scores)
    if isinstance(parsed, ParsedRun):
        return parsed
    counts, globals_ = parsed
    reasons = {}
    for entry in body["globals"]:
        onolys = entry["onolys"]
        reason = onolys.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise ValueError("Global reason must be text")
        reasons[entry["item_id"]] = GlobalReason(
            reason=reason or "",
            evidence=tuple(Evidence(turn_id=e["turn_id"], quote=e["quote"])
                           for e in onolys.get("evidence") or ()))
    instances: list[Instance] = []
    rationales: dict[int, str] = {}
    turn_codes: dict[str, set[str]] = {}
    for behaviour in body["behaviours"]:
        code = behaviour["item_id"]
        for inst in behaviour.get("instances") or ():
            ref = len(instances)
            instances.append(Instance(ref=ref, code=code, turn_id=inst["turn_id"],
                                      quote=inst["quote"]))
            rationales[ref] = inst.get("rationale") or ""
            turn_codes.setdefault(inst["turn_id"], set()).add(code)
    return ParsedRun(
        engine=engine, status="ok", reason=None, counts=counts, globals=globals_,
        global_reasons=reasons, instances=tuple(instances), rationales=rationales,
        turn_codes={k: frozenset(v) for k, v in turn_codes.items()}, has_lines=True,
        tips=tuple(tips))
