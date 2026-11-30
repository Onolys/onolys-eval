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
from onolys_eval_backend.runs.models import (
    DuplicateRuns,
    ModelKindMismatch,
    RunInputError,
    RunRequest,
)

router = APIRouter()


@router.post("/v1/runs")
def post_run(request: Request, body: RunRequest):
    try:
        launch_id, runs = create_run(
            request.app.state.services,
            request.app.state.config,
            body,
            request.state.user_email,
        )
        return {"launch_id": launch_id, "runs": runs}
    except HTTPException:
        raise
    except (SelectionError, RunTooLarge) as error:
        raise HTTPException(422, str(error)) from None
    except ModelKindMismatch as error:
        raise HTTPException(422, error.detail) from None
    except (RunInputError, SessionImportError) as error:
        raise HTTPException(422, str(error)) from None
    except DuplicateRuns as error:
        raise HTTPException(409, {"code": "duplicate_runs", "matches": error.matches}) from None
    except (ValueError, BlobNotFoundError, InputError, InvalidCodedSpan, SessionTooLong):
        raise HTTPException(422, "Invalid run selection or input.") from None
    except Exception:
        raise HTTPException(503, "Run creation unavailable.") from None


@router.post("/v1/runs/{run_id}/cancel")
def cancel_run(request: Request, run_id: str):
    """Set this run's cancellation flag so the tick can cancel unstarted cells.

    Claimed cells can finish. Repeating the request preserves the original cancellation time.
    """
    repository = request.app.state.services.repository
    if not repository.cancel_run(run_id, at=datetime.now(UTC).isoformat()):
        raise HTTPException(404, "Run not found.")
    run = repository.get_run(run_id)
    return {"run_id": run_id, "status": run["status"], "cancelled_at": run.get("cancelled_at")}
