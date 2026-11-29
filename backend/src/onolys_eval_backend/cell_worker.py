"""Execute leased eval cells through the public engine and one shared LiteLLM Router."""

import asyncio
import logging
import math
from datetime import UTC, datetime, timedelta
from threading import RLock
from time import monotonic
from uuid import uuid4

import jsonschema
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from google.api_core.exceptions import (
    Aborted,
    DeadlineExceeded,
    ServiceUnavailable,
    TooManyRequests,
)
from onolys_api.data.blobs import pack
from onolys_engine import (
    ConfigError,
    Engine,
    EngineError,
    LLMConfig,
    MetricsCollector,
    OutputInvalid,
    RunOptions,
    RunRequest,
    make_client,
)
from pydantic import BaseModel, ConfigDict, Field

from onolys_eval_backend.constants import CELL_LEASE_S, REPORT_PREFIX
from onolys_eval_backend.eval_sessions import canonical_sha256, read_transcript

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tasks")
TRANSIENT_STORAGE = (Aborted, DeadlineExceeded, ServiceUnavailable, TooManyRequests)


def _usage(metrics):
    fields = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
    rows = metrics.records
    costs = [row.get("cost_usd") for row in rows]
    return {
        "calls": len(rows),
        **{field: sum(max(0, int(row.get(field) or 0)) for row in rows) for field in fields},
        "cost_usd": sum(costs) if all(isinstance(c, (int, float)) and math.isfinite(c)
                                    for c in costs) else None,
    }


def _error_code(error):
    if isinstance(error, (OutputInvalid, jsonschema.ValidationError)):
        return "output_invalid"
    if isinstance(error, TimeoutError):
        return "deadline_exceeded"
    if isinstance(error, ConfigError):
        return "configuration_error"
    if isinstance(error, EngineError):
        return getattr(error, "code", "run_failed")
    return "internal_error"


class CellWorker:
    def __init__(self, repository, config, *, llm_factory=None, engine_loader=Engine.load,
                 clock=lambda: datetime.now(UTC)):
        self.repository, self.config = repository, config
        self.llm_factory, self.engine_loader, self.clock = llm_factory, engine_loader, clock
        self._router = None
        self._router_lock = RLock()

    @property
    def llm_router(self):
        from litellm import Router

        with self._router_lock:
            if self._router is None:
                self._router = Router(
                    model_list=[], num_retries=self.config.internal_retries,
                    allowed_fails=self.config.router_allowed_fails,
                    cooldown_time=self.config.router_cooldown_s,
                )
            return self._router

    def _llm(self, cell):
        if self.llm_factory is not None:
            return self.llm_factory(cell)
        from litellm.types.router import Deployment

        route, alias = cell.route_snapshot.route, cell.route_snapshot.alias
        params = {"model": route.litellm_id}
        if route.api_key_env:
            params["api_key"] = f"os.environ/{route.api_key_env}"
        with self._router_lock:
            shared = self.llm_router
            shared.add_deployment(Deployment(
                model_name=alias, litellm_params=params, model_info={"id": alias},
            ))
        return make_client(LLMConfig(routes={alias: route}), router=shared)

    async def execute(self, cell_id: str) -> str:
        repo, owner, now = self.repository, uuid4().hex, self.clock()
        outcome = await asyncio.to_thread(
            repo.claim_cell, cell_id, owner, now, now + timedelta(seconds=CELL_LEASE_S)
        )
        if outcome != "claimed":
            return outcome
        cell = None
        metrics, started = MetricsCollector(), monotonic()
        try:
            cell = await asyncio.to_thread(repo.get_cell, cell_id)
            if cell is None:
                return "missing"
            fields = {"run_id": cell_id, "cell_id": cell_id, "eval_run_id": cell.eval_run_id}
            logger.info("cell_started", extra={"json_fields": {**fields, "attempt": cell.attempt}})
            try:
                session = await asyncio.to_thread(repo.get_session, cell.sid)
                if session is None:
                    raise ValueError("Eval session not found")
                transcript = await asyncio.to_thread(read_transcript, repo.db.blobs, session)
                engine = self.engine_loader(cell.engine)
                schema = engine.output_schema()
                if schema is None:
                    raise ConfigError("Evaluation has no output schema")
                request = RunRequest(
                    transcript=transcript,
                    speaker_map={"subject": session.clinician_speaker},
                    change_goal=session.change_goal, language=session.language,
                    coded_span=session.coded_span, model=cell.route_snapshot.alias,
                    code_version=cell.git_sha, seed=cell.cell_id,
                )
                llm = await asyncio.to_thread(self._llm, cell)
                result = await engine.run(request, RunOptions(
                    llm=llm, metrics=metrics, request_id=cell.cell_id,
                    deadline=asyncio.get_running_loop().time() + self.config.cell_timeout_s,
                ))
                jsonschema.validate(result.output, schema)
                key = (f"{REPORT_PREFIX}/{cell.cell_id}/{cell.attempt}/"
                       f"{canonical_sha256(result.output)}.json")
                pointer = await asyncio.to_thread(pack, repo.db.blobs, key, result.output)
                updates = {
                    "status": "done", "report": None if pointer else result.output,
                    "report_pointer": pointer.model_dump() if pointer else None,
                    "usage": result.run_info.usage.model_dump(mode="json"), "error": None,
                    "run_info": result.run_info.model_dump(mode="json"),
                }
            except TRANSIENT_STORAGE:
                raise
            except Exception as error:
                updates = {"status": "failed", "error": {"code": _error_code(error)},
                           "usage": _usage(metrics), "report": None, "report_pointer": None}
            updates["timing"] = {"elapsed_s": round(monotonic() - started, 3)}
            saved = await asyncio.to_thread(
                repo.finish_cell, cell_id, owner, cell.attempt, updates, now=self.clock()
            )
        except TRANSIENT_STORAGE:
            try:
                await asyncio.to_thread(
                    repo.retry_cell, cell_id, owner, cell.attempt if cell else None
                )
            except TRANSIENT_STORAGE:
                pass  # The bounded sweep recovers an expired lease after an ongoing outage.
            raise
        logger.info("cell_finished", extra={"json_fields": {
            **fields, "status": updates["status"], "saved": bool(saved)}})
        return updates["status"] if saved else "stale"


class CellTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cell_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")


@router.post("/cell")
async def execute_cell(body: CellTask, request: Request):
    try:
        result = await request.app.state.services.worker.execute(body.cell_id)
    except TRANSIENT_STORAGE:
        return JSONResponse({"status": "retry"}, status_code=503)
    return JSONResponse({"status": result}, status_code=503 if result == "busy" else 200)
