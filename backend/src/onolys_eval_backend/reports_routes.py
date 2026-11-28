"""Report endpoints: list the shipped reports, or evaluate one over the chosen combos."""
from fastapi import APIRouter, Request

from onolys_eval_backend.compare_routes import _error, _view, envelope
from onolys_eval_backend.reports import evaluate

router = APIRouter(prefix="/v1/eval-runs/{eval_run_id}/reports")


@router.get("")
def list_reports(request: Request, eval_run_id: str):
    return {"reports": [{"id": r.report, "title": r.title}
                        for r in request.app.state.reports.values()]}


@router.get("/{report_id}")
def get_report(request: Request, eval_run_id: str, report_id: str, combos: str | None = None):
    report = request.app.state.reports.get(report_id)
    if report is None:
        _error(404, "not_found")
    data = _view(request, eval_run_id, combos)
    return {**evaluate(report, data, data.keys),
            "meta": {**envelope(data), "skipped_combos": sorted(data.skipped),
                     "cohorts": data.metrics.cohorts}}
