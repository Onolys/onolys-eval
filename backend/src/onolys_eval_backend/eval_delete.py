"""Delete only one eval group's native cells and output blobs, then its group doc."""

import hashlib
import hmac
import logging

from fastapi import APIRouter, HTTPException, Request

from onolys_eval_backend.constants import (
    DELETE_MAX_ATTEMPTS as MAX_ATTEMPTS,
)
from onolys_eval_backend.constants import (
    DELETE_RETRY_DELAY_S as RETRY_DELAY_S,
)
from onolys_eval_backend.constants import (
    TERMINAL_RUN_STATES,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _email_hash(services, email: str) -> str:
    key = services.config.uid_hmac_key.get_secret_value().encode()
    return hmac.new(key, email.encode(), hashlib.sha256).hexdigest()[:16]


def _release_slots(services, doc: dict, run_ids: list[str]) -> None:
    for entry_ref in run_ids:
        for combo in doc.get("saved_config", {}).get("resolved_combos", {}).values():
            services.repository.release_slot(combo["route"]["litellm_id"].split("/")[0], entry_ref)


def _delete_all(services, doc: dict) -> None:
    run_ids = []
    for cell in services.repository.list_cells(doc["eval_run_id"]):
        services.repository.delete_cell(cell.cell_id)
        run_ids.append(cell.cell_id)
    _release_slots(services, doc, run_ids)


def run_delete(services, eval_run_id: str, n: int) -> str:
    """One delete attempt: "deleted", "noop" (nothing to do / not deleting) or "failed"."""
    repository = services.repository
    doc = repository.get_run(eval_run_id)
    if doc is None or doc.get("status") != "deleting":
        return "noop"
    try:
        _delete_all(services, doc)
        repository.delete_run(eval_run_id)  # (4) the group doc, last
    except Exception:
        logger.exception(
            "eval_run_delete_failed", extra={"json_fields": {"eval_run_id": eval_run_id, "n": n}}
        )
        repository.update_run(eval_run_id, {"delete_error": "internal_error", "delete_n": n})
        if n < MAX_ATTEMPTS:
            services.queue.enqueue(
                "delete", {"eval_run_id": eval_run_id, "n": n + 1}, delay_seconds=RETRY_DELAY_S,
                task_id=f"{eval_run_id}-delete-{n + 1}",
            )
        return "failed"
    logger.info("eval_run_deleted", extra={"json_fields": {"eval_run_id": eval_run_id}})
    return "deleted"


@router.post("/v1/runs/{run_id}/delete", status_code=202)
def delete_run(request: Request, run_id: str, body: dict):
    services = request.app.state.services
    if body.get("confirm_run_id") != run_id:
        raise HTTPException(422, "confirm_run_id must equal the run id.")
    repository = services.repository
    doc = repository.get_run(run_id)
    if doc is None:
        raise HTTPException(404, "Run not found.")
    if doc.get("status") not in TERMINAL_RUN_STATES | {"deleting"}:
        raise HTTPException(409, {
            "code": "run_active",
            "message": "Cancel the run and wait for it to finish before deleting it.",
        })
    n = int(doc.get("delete_n") or 0) + 1
    repository.update_run(run_id, {"status": "deleting", "delete_n": n, "delete_error": None})
    logger.info(
        "eval_run_delete_requested",
        extra={"json_fields": {"eval_run_id": run_id,
                               "email_hash": _email_hash(services, request.state.user_email)}},
    )
    services.queue.enqueue(
        "delete", {"eval_run_id": run_id, "n": n}, task_id=f"{run_id}-delete-{n}",
    )
    return {"run_id": run_id, "status": "deleting"}


def dispatch_delete(services, body: dict):
    eval_run_id, n = body.get("eval_run_id"), body.get("n")
    if not isinstance(eval_run_id, str) or not eval_run_id or not isinstance(n, int) or n < 1:
        raise HTTPException(422, "An eval run id and attempt number are required.")
    run_delete(services, eval_run_id, n)
    return {"status": "ok"}


@router.post("/tasks/delete")
def delete_task(request: Request, body: dict):
    return dispatch_delete(request.app.state.services, body)
