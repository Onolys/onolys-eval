"""Shared request-side loading for the report and compare routes."""
from fastapi import HTTPException, Request

from onolys_eval_backend.compare.data import load_compare_data
from onolys_eval_backend.compare.errors import CompareError
from onolys_eval_backend.compare.loader import CompareLoader
from onolys_eval_backend.compare.source import ServiceEvalRunSource
from onolys_eval_backend.constants import MAX_COMPARE_RUNS


def fail(status, code):
    raise HTTPException(status, {"code": code, "message": code.replace("_", " ")})


def load_view(request: Request, runs: str = ""):
    if "combos" in request.query_params:
        fail(422, "invalid_combos")
    if len(request.query_params.getlist("runs")) > 1:
        fail(422, "invalid_runs")
    services = request.app.state.services
    loader = CompareLoader(ServiceEvalRunSource(services), services.prices,
                           request.app.state.compare_cache)
    try:
        return load_compare_data(loader, services.prices, runs.split(",", MAX_COMPARE_RUNS))
    except CompareError as e:
        fail(e.status, e.code)
