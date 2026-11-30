"""Eval app factory: CORS -> user/task auth -> routes, with injectable services."""

import logging
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from google.cloud.logging.handlers import StructuredLogHandler

from onolys_eval_backend.allowlist import ClaimsVerifier
from onolys_eval_backend.auth import EvalAuthMiddleware, TokenVerifier
from onolys_eval_backend.compare.cache import CompareCache
from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.reports import load_reports
from onolys_eval_backend.services import EvalServices


def configure_logging() -> None:
    """Emit JSON log lines on stdout, which Cloud Run turns into `jsonPayload` (the `json_fields`
    passed on a log call, such as `run_id`, become top-level fields)."""
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not any(isinstance(h, StructuredLogHandler) for h in root.handlers):
        root.addHandler(StructuredLogHandler(stream=sys.stdout))


def create_app(
    config: EvalConfig | None = None,
    verifier: ClaimsVerifier | None = None,
    *,
    task_verifier: TokenVerifier | None = None,
    services: object | None = None,
) -> FastAPI:
    from onolys_eval_backend.catalog import router as catalog_router
    from onolys_eval_backend.cell_worker import router as worker_router
    from onolys_eval_backend.engine_changelog import router as engine_changelog_router
    from onolys_eval_backend.eval_delete import router as delete_router
    from onolys_eval_backend.read_runs import router as read_runs_router
    from onolys_eval_backend.reports_routes import compare_router
    from onolys_eval_backend.runs.routes import router as runs_router
    from onolys_eval_backend.scheduler.tasks import router as scheduler_router
    from onolys_eval_backend.uploads.audio import router as audio_upload_router
    from onolys_eval_backend.uploads.common import install_error_handler
    from onolys_eval_backend.uploads.direct import router as direct_upload_router
    from onolys_eval_backend.uploads.status import router as upload_status_router
    from onolys_eval_backend.uploads.transcribe import router as transcribe_router

    if config is None:
        config = EvalConfig()
    configure_logging()
    app = FastAPI(title="Onolys eval backend", docs_url=None, redoc_url=None, openapi_url=None)
    # Routers access these through request.app.state; construction performs no cloud I/O.
    app.state.config = config
    app.state.catalog = EvalServices(config)
    app.state.services = services if services is not None else app.state.catalog
    app.state.compare_cache = CompareCache()
    app.state.reports = load_reports()
    app.include_router(compare_router)
    app.include_router(catalog_router)
    app.include_router(engine_changelog_router)
    app.include_router(direct_upload_router)
    app.include_router(audio_upload_router)
    app.include_router(upload_status_router)
    app.include_router(transcribe_router)
    app.include_router(runs_router)
    app.include_router(read_runs_router)
    app.include_router(scheduler_router)
    app.include_router(delete_router)
    app.include_router(worker_router)
    install_error_handler(app)
    from onolys_eval_backend.task_dispatch import bind_local_tasks

    bind_local_tasks(app.state.services)

    @app.get("/v1/me")
    async def me() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.add_middleware(
        EvalAuthMiddleware, config=config, verifier=verifier, task_verifier=task_verifier
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["authorization", "content-type"],
        allow_credentials=False,
    )
    return app
