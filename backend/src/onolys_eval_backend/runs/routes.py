"""Eval run routes: create and cancel."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from onolys_api.data.blobs import BlobNotFoundError
from onolys_engine import InputError, InvalidCodedSpan, SessionTooLong

from onolys_eval_backend.eval_sessions import (
    SessionImportError,
)
from onolys_eval_backend.matrix import (
    RunTooLarge,
    SelectionError,
)
from onolys_eval_backend.runs.create import create_run
from onolys_eval_backend.runs.models import RunInputError, RunRequest, SavedInputUnavailable

router = APIRouter()


@router.post("/v1/runs")
def post_run(request: Request, body: RunRequest):
    services = request.app.state.services
    try:
        rid, status = create_run(
            services,
            request.app.state.config,
            body,
            request.state.user_email,
        )
        return {
            "run_id": rid,
            "status": status,
            "engines": [services.repository.get_run(rid)["engine"]],
        }
    except HTTPException:
        raise
    except (SelectionError, RunTooLarge) as error:
        raise HTTPException(422, str(error)) from None
    except (RunInputError, SessionImportError) as error:
        raise HTTPException(422, str(error)) from None
    except SavedInputUnavailable as error:
        raise HTTPException(409, str(error)) from None
    except (ValueError, BlobNotFoundError, InputError, InvalidCodedSpan, SessionTooLong):
        raise HTTPException(422, "Invalid run selection or input.") from None
    except Exception:
        raise HTTPException(503, "Run creation unavailable.") from None


@router.post("/v1/runs/{run_id}/cancel")
def cancel_run(request: Request, run_id: str):
    """Stop new runs only. Only the flags are written here, in one transaction; the tick
    marks unstarted cells `cancelled` (it owns every other write to the group doc, so a cancel
    cannot be lost to, or clobber, a concurrent tick). In-flight runs finish; idempotent; a
    terminal or already-cancelled run is a no-op (the repository ignores non-active runs)."""
    repository = request.app.state.services.repository
    if not repository.cancel_run(run_id, at=datetime.now(UTC).isoformat()):
        raise HTTPException(404, "Run not found.")
    run = repository.get_run(run_id)
    return {"run_id": run_id, "status": run["status"], "cancelled_at": run.get("cancelled_at")}
