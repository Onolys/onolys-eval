"""Trusted task routes and local delivery for ticks and sweeps."""

from fastapi import APIRouter, HTTPException, Request

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES as ACTIVE,
)
from onolys_eval_backend.scheduler.recovery import (
    run_sweep,
)
from onolys_eval_backend.scheduler.tick import run_tick

router = APIRouter()


def dispatch_tick(services, body: dict):
    eval_run_id, n = body.get("eval_run_id"), body.get("n")
    if not isinstance(eval_run_id, str) or not eval_run_id or not isinstance(n, int) or n < 1:
        raise HTTPException(422, "An eval run id and tick number are required.")
    if body.get("recover") is True:
        doc = services.repository.get_run(eval_run_id)
        if doc is None or doc.get("status") not in ACTIVE:
            return {"status": "ok"}
        n = doc["tick_seq"]
    run_tick(
        services, eval_run_id, n,
        continuation_key=body.get("resume_key") if body.get("recover") is True else None,
    )  # busy work has queued its own durable recovery timer
    return {"status": "ok"}


def dispatch_sweep(services, body: dict):
    cursor = body.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 4096):
        raise HTTPException(422, "Invalid sweep cursor.")
    return {"status": "ok", "scanned": run_sweep(services, cursor)}


@router.post("/tasks/tick")
def tick_task(request: Request, body: dict):
    return dispatch_tick(request.app.state.services, body)


@router.post("/tasks/sweep")
def sweep_task(request: Request, body: dict | None = None):
    return dispatch_sweep(request.app.state.services, body or {})
