"""Shared upload helpers: errors, stored-upload reads, response shape."""

import asyncio
from datetime import UTC, datetime

from fastapi import HTTPException
from fastapi.responses import JSONResponse


def utc_now():
    return datetime.now(UTC)


def error(status, code, message):
    raise HTTPException(status, detail={"code": code, "message": message})


def bundle(request):
    return request.app.state.services


async def read_upload(request, upload_id):
    saved = await asyncio.to_thread(bundle(request).repository.get_upload, upload_id)
    if saved is None:
        error(404, "not_found", "Upload not found.")
    return saved


async def discard_candidate(bucket, path):
    # Only an unpublished, UUID-named candidate may be removed. Never remove a
    # published transcript: a run or concurrent reader may still reference it.
    delete = getattr(bucket, "delete", None)
    if delete is not None:
        try:
            await asyncio.to_thread(delete, path)
        except Exception:
            pass  # Best effort; cleanup must not turn a lost race into a user failure.


def response(upload_id, saved):
    data = {
        "upload_id": upload_id,
        "status": saved["status"],
        "has_gold": saved["has_gold"],
        "speakers": saved.get("speakers", []),
    }
    if saved.get("error"):
        data["error"] = saved["error"]
    return data


def install_error_handler(app):
    @app.exception_handler(HTTPException)
    async def public_error(request, exc):
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
