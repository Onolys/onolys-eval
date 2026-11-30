"""Project saved scores, reasons and tips for the globals comparison."""
from collections.abc import Mapping, Sequence

from onolys_eval.constants import EVALUATIONS_WITHOUT_REASONS
from onolys_eval.metrics.operations import final_attempts
from onolys_eval.summary.run_report import GlobalReason, ParsedRun
from onolys_eval.summary.transcript_view import TurnView

from onolys_eval_backend.compare.loader import CompareProjection, verify_tip_quotes


def verified_evidence(reason: GlobalReason, turns: Mapping[str, TurnView]) -> list[dict[str, str]]:
    """Keep verbatim evidence from the turn cited in a run's coded span."""
    return [{"turn_id": e.turn_id, "quote": e.quote} for e in reason.evidence
            if isinstance(e.turn_id, str) and e.turn_id in turns
            and isinstance(e.quote, str) and e.quote and e.quote in turns[e.turn_id].text]


def _repeat_globals(repeat: int, parsed: ParsedRun, selected: Sequence[str],
                    turns: Sequence[TurnView]) -> dict:
    scores = {key: parsed.globals[key] for key in selected if key in parsed.globals}
    reasons = {}
    turns_by_id = {turn.id: turn for turn in turns}
    quote_only = parsed.engine in EVALUATIONS_WITHOUT_REASONS
    for key in scores:
        reason = parsed.global_reasons.get(key)
        if reason is None:
            continue
        snippet = {"evidence": verified_evidence(reason, turns_by_id)}
        if not quote_only:
            snippet.update(reason=reason.reason, withheld=not reason.reason)
        reasons[key] = snippet
    result = {"repeat": repeat, "globals": scores, "reasons": reasons,
              "tips": [tip.model_dump(mode="json") for tip in parsed.tips]}
    if not scores:
        result["na"] = {"reason": parsed.reason or "no global output"}
    return result


def session_globals(
    projection: CompareProjection, sid: str, runs: Sequence[str], selected: Sequence[str],
    turns_by_run: Mapping[str, Sequence[TurnView]],
) -> dict:
    """Build a row for a session whose saved transcript has been verified."""
    session = projection.sessions[sid]
    human = session.gold.globals
    repeats = {key: [] for key in runs}
    saved = {run.cell["run_id"]: run for run in projection.runs if run.cell["sid"] == sid}
    # The source projects a cell for every planned repeat of each run, including unstarted cells.
    for cell in final_attempts(cell for cell in projection.attempts if cell["sid"] == sid):
        repeat = cell["repeat"]
        run_id = cell["run_id"]
        run = saved.get(run_id)
        if run is None:
            reason = {"failed": "Run failed", "cancelled": "Run cancelled"}.get(
                cell["status"], "No saved output")
            result = {"repeat": repeat, "globals": {}, "reasons": {}, "tips": [],
                      "na": {"reason": reason}}
        else:
            turns = turns_by_run[run_id]
            parsed = run.parsed
            if session.transcript_changed:
                # The freshly verified transcript was unavailable when this projection was cached.
                parsed = verify_tip_quotes(parsed, run_id, turns)
            result = _repeat_globals(repeat, parsed, selected, turns)
        repeats[cell["combo_key"]].append(result)
    return {"session_id": sid, "human": {key: human[key] for key in selected if key in human},
            "runs": repeats}
