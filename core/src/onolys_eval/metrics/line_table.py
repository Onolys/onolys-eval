"""Compose per-session agreement and the paired Overview result into table rows."""
from collections.abc import Sequence

from .line_drilldown import NO_RESULT
from .lines import (
    MISSING_HUMAN,
    LineMetrics,
    aligned,
    compute_line_metrics,
    line_cohort,
    line_na_reason,
)


def _row(session_id: str, human_count: int, result: LineMetrics, keys: Sequence[str]):
    runs = {}
    for key in keys:
        line = result.combos.get(key)
        cell = {"value": line.line_accuracy if line else None, "aligned": line.aligned if line else 0}
        if cell["value"] is None:
            if line and not line.lane and not line.sessions:
                reason = NO_RESULT
            elif session_id == "all" and not human_count and result.missing:
                reason = "no paired labeled sessions"
            else:
                reason = line_na_reason(result, line)
            cell["na"] = {"reason": reason}
        runs[key] = cell
    return {"session_id": session_id, "human": {"aligned": human_count}, "runs": runs}


def line_table(data):
    """Summarize the selected runs on each session and on the shared paired cohort."""
    if not any(s.human.utterance_codes is not None for s in data.line_sessions):
        return {"rows": [], "missing": MISSING_HUMAN}

    codes, keys, paired = line_cohort(data)
    dataset = data.projection.group.get("dataset_id")
    universe = frozenset(codes)
    rows = []
    for session in data.line_sessions:
        result = compute_line_metrics([session], keys, codes, dataset)
        rows.append(_row(session.session_id, len(aligned(session, universe)), result, keys))

    human_count = sum(len(aligned(session, universe)) for session in paired)
    rows.append(_row("all", human_count, data.line_result, keys))
    return {"rows": rows}
