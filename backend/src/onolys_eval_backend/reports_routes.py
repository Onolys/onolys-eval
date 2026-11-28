"""Report endpoints: list the shipped reports, or evaluate one over the chosen combos."""
from fastapi import APIRouter, Request
from onolys_eval.metrics.lines import LineSession, _aligned
from onolys_eval.summary.gold_view import label_coverage

from onolys_eval_backend.compare_routes import fail, load_view
from onolys_eval_backend.reports import evaluate

router = APIRouter(prefix="/v1/eval-runs/{eval_run_id}/reports")


def envelope(v):
    """The fields every report carries: run header, combos, coverage, exclusions, labels."""
    group = v.projection.group
    labels = label_coverage(group.get("dataset_id"))
    header = {"name": group.get("name"), "dataset_id": group.get("dataset_id"),
              "sessions": len(v.sessions), "repeats": group["repeats"],
              "progress": group.get("progress") or {
                  key: group.get(key) or 0
                  for key in ("done_units", "total_units", "skipped_units")},
              "line_sessions": [{"session_id": sid, "matched_lines": None
                  if s.transcript_changed else len(_aligned(
                      LineSession(sid, s.gold, s.turns, {}), frozenset(s.gold.counts)))}
                  for sid, s in v.projection.sessions.items()],
              "label_coverage": None if labels is None else {
                  "counts": list(labels.counts), "globals": list(labels.globals),
                  "line_labels": labels.line_labels}, "coverage": v.common["coverage"]}
    return {**v.common, "header": header}


@router.get("")
def list_reports(request: Request, eval_run_id: str):
    return {"reports": [{"id": r.report, "title": r.title}
                        for r in request.app.state.reports.values()]}


@router.get("/{report_id}")
def get_report(request: Request, eval_run_id: str, report_id: str, combos: str | None = None):
    report = request.app.state.reports.get(report_id)
    if report is None:
        fail(404, "not_found")
    data = load_view(request, eval_run_id, combos)
    return {**evaluate(report, data, data.keys),
            "meta": {**envelope(data), "skipped_combos": sorted(data.skipped),
                     "cohorts": data.metrics.cohorts}}
