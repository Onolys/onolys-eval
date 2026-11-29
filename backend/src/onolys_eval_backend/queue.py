"""Eval task payloads over the API's shared delivery implementations."""

import json
from typing import Any, Literal
from uuid import uuid4

from onolys_api.tasks.queue import HttpTask, HttpTaskQueue, InProcessQueue, Queue
from pydantic import BaseModel, Field

from onolys_eval_backend.constants import TASK_DEADLINE_S


class EvalTask(BaseModel):
    kind: Literal["cell", "tick", "delete", "transcribe", "sweep"]
    payload: dict[str, Any]
    task_id: str = Field(default_factory=lambda: uuid4().hex)


def _http_task(task: EvalTask) -> HttpTask:
    body = json.dumps(task.payload, allow_nan=False).encode()
    return HttpTask(task.task_id, f"/tasks/{task.kind}", body, TASK_DEADLINE_S)


class TaskQueue:
    """Keep eval task identity while delegating transport, deduplication and retries."""

    def __init__(self, config, *, client=None, dispatcher=None):
        self._dispatcher = dispatcher
        self.transport: Queue[EvalTask]
        if config.environment in {"local", "test"}:
            self.transport = InProcessQueue[EvalTask](
                self._dispatch, auto=config.environment == "local",
                task_name_fn=lambda task: task.task_id,
            )
        else:
            self.transport = HttpTaskQueue[EvalTask](
                project=config.project, region=config.region, queue=config.tasks_queue,
                worker_url=config.worker_url, invoker_email=config.tasks_sa,
                audience=config.task_audience, to_task=_http_task, client=client,
            )

    def _dispatch(self, task, retry):
        if self._dispatcher is None:
            raise RuntimeError("no dispatcher bound")
        return self._dispatcher(task, retry)

    def bind(self, dispatcher):
        """Deliver local tasks through `dispatcher`; the cloud transport never calls it."""
        self._dispatcher = dispatcher

    def enqueue(self, kind, payload, *, delay_seconds=0, task_id=None):
        task = EvalTask(kind=kind, payload=payload, **({"task_id": task_id} if task_id else {}))
        self.transport.enqueue(task, delay_seconds)
