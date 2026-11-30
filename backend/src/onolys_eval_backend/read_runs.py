"""Authenticated history, unit outputs, and reruns from saved snapshots."""

import base64
import binascii
import json
import logging
import re

from fastapi import APIRouter, HTTPException, Query, Request

from onolys_eval_backend import eval_view
from onolys_eval_backend.runs.create import rerun_saved
from onolys_eval_backend.runs.models import ModelKindMismatch, RerunRequest, SavedInputUnavailable
from onolys_eval_backend.scheduler.recovery import ensure_tick

router = APIRouter()
logger = logging.getLogger(__name__)
SUMMARY_FIELDS = (
    "name",
    "description",
    "status",
    "created_at",
    "cancel_requested",
    "cancelled_at",
    "input",
    "launch_id",
    "engine",
    "combo",
    "combo_key",
    "session_set_hash",
    "session_count",
    "repeats",
    "change_goal",
    "language",
    "coded_span",
    "total_units",
    "completed_units",
    "done_units",
    "failed_units",
    "cancelled_units",
    "usage",
    "cost_usd_est",
    "unpriced_units",
    "engine_version",
    "engine_git_sha",
    "eval_git_sha",
)
def _valid_id(value):
    # Reject Firestore path syntax before passing any document ID to a repository.
    return re.fullmatch(r"[A-Za-z0-9_-]+", value) is not None


def _run(repository, rid):
    run = repository.get_run(rid) if _valid_id(rid) else None
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


def run_summary(rid, run):
    """Allowlist the public saved fields so storage paths never become API fields."""
    out = {"run_id": rid, **{key: run.get(key) for key in SUMMARY_FIELDS}}
    error = run.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    out["error"] = {"code": code} if code else None  # code only; never the raw error body
    return out


def _decode_cursor(cursor):
    try:
        created_at, rid = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        if isinstance(created_at, str) and isinstance(rid, str) and _valid_id(rid):
            return created_at, rid
    except (ValueError, TypeError, binascii.Error):
        pass
    raise HTTPException(422, "Invalid cursor.")


def _encode_cursor(created_at, rid):
    return base64.urlsafe_b64encode(json.dumps([created_at, rid]).encode()).decode()


@router.get("/v1/runs")
def history(
    request: Request,
    limit: int = Query(100, ge=1, le=200),
    cursor: str | None = Query(None, max_length=512),
):
    """Newest first. `next_cursor` (null on the last page) continues the listing."""
    repository = request.app.state.services.repository
    runs, more = repository.list_runs_page(limit, _decode_cursor(cursor) if cursor else None)
    last = list(runs.items())[-1] if runs else None
    return {
        "runs": [run_summary(rid, run) for rid, run in runs.items()],
        "next_cursor": _encode_cursor(last[1]["created_at"], last[0]) if more and last else None,
    }


@router.get("/v1/runs/{run_id}")
def run_detail(request: Request, run_id: str):
    services = request.app.state.services
    run = _run(services.repository, run_id)
    try:  # safety net only: a stalled tick chain is restarted; nothing else needs GET to finish
        ensure_tick(services, run_id, run)
    except Exception:
        logger.exception("tick_reenqueue_failed", extra={"json_fields": {"eval_run_id": run_id}})
    units = eval_view.build_units(services, run)
    # Outputs are fetched through /units/{id}/output; compare has dedicated read routes.
    counts = eval_view.live_counts(units)
    summary = run_summary(run_id, run)
    if summary["status"] == "queued" and counts["running_units"]:
        summary["status"] = "running"  # the scheduler has not ticked yet; never show "queued"
    return {
        **summary,
        **counts,
        "units": units,
    }


@router.get("/v1/runs/{run_id}/units/{unit_id}/output")
def unit_output(request: Request, run_id: str, unit_id: str):
    services = request.app.state.services
    run = _run(services.repository, run_id)
    # Only units of this eval run resolve: a run id from another group, or any path, is a 404.
    output = eval_view.output_for(services, run, unit_id) if _valid_id(unit_id) else None
    if not isinstance(output, dict):
        raise HTTPException(404, "Unit output not found.")
    return output


@router.post("/v1/runs/{run_id}/rerun")
def rerun(request: Request, run_id: str, body: RerunRequest | None = None):
    services = request.app.state.services
    saved = _run(services.repository, run_id)
    try:
        return rerun_saved(services, saved, body, request.state.user_email)
    except ModelKindMismatch as error:
        raise HTTPException(422, error.detail) from None
    except SavedInputUnavailable as error:
        raise HTTPException(409, str(error)) from None
    except (ValueError, KeyError):
        raise HTTPException(422, "Invalid saved run configuration.") from None
    except Exception:
        raise HTTPException(503, "Run creation unavailable.") from None
