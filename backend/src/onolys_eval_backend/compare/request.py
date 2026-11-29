"""Shared request-side loading for the report and compare routes."""
from fastapi import HTTPException

from onolys_eval_backend.compare.data import load_compare_data
from onolys_eval_backend.compare.errors import CompareError
from onolys_eval_backend.compare.loader import CompareLoader
from onolys_eval_backend.compare.source import ServiceEvalRunSource


def fail(status, code):
    raise HTTPException(status, {"code": code, "message": code.replace("_", " ")})


def load_view(request, eval_run_id, combos):
    services = request.app.state.services
    loader = CompareLoader(ServiceEvalRunSource(services), services.prices,
                           request.app.state.compare_cache)
    try:
        return load_compare_data(loader, services.prices, eval_run_id, combos)
    except CompareError as e:
        fail(e.status, e.code)
