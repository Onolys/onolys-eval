"""In-memory human projections, parsed runs and session inputs for metric tests."""
from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
from onolys_eval.metrics.agreement import SessionInput
from onolys_eval.summary.gold_view import GoldProjection
from onolys_eval.summary.run_report import ParsedRun

ZERO = dict.fromkeys(COUNT_IDS, 0)
G3 = dict.fromkeys(GLOBAL_IDS, 3)


def human(counts=None, globals_=None):
    return GoldProjection(None, dict(counts if counts is not None else ZERO),
                          dict(globals_ if globals_ is not None else G3), None, None)


def run(counts=None, globals_=None):
    return ParsedRun("miti", "ok", None, {**ZERO, **(counts or {})}, dict(globals_ or G3))


def sess(sid, h, **combos):
    return SessionInput(sid, h, combos)


def q(n):
    return {"question": n}
