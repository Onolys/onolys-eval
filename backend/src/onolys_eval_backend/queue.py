"""Eval task payloads over the API's shared delivery implementations."""

import json
from typing import Any, Literal
from uuid import uuid4

from onolys_api.tasks.queue import HttpTaskQueue, InProcessQueue
from pydantic import BaseModel, Field

from onolys_eval_backend.constants import TASK_DEADLINE_S


class EvalTask(BaseModel):
    kind: Literal["cell", "tick", "delete", "transcribe", "sweep"]
    payload: dict[str, Any]
    task_id: str = Field(default_factory=lambda: uuid4().hex)


class TaskQueue:
    """Keep eval task identity while delegating transport, deduplication and retries."""

    def __init__(self, config, *, client=None, dispatcher=None):
        if config.environment in {"local", "test"}:
            self.transport = InProcessQueue(
                dispatcher, auto=config.environment == "local",
                task_name_fn=lambda task: task.task_id,
            )
        else:
            self.transport = HttpTaskQueue(
                project=config.project, region=config.region, queue=config.tasks_queue,
                worker_url=config.worker_url, invoker_email=config.tasks_sa,
                audience=config.task_audience, client=client,
            )

    def bind(self, dispatcher):
        if isinstance(self.transport, InProcessQueue):
            self.transport.bind(dispatcher)

    def enqueue(self, kind, payload, *, delay_seconds=0, task_id=None):
        task = EvalTask(kind=kind, payload=payload, **({"task_id": task_id} if task_id else {}))
        if isinstance(self.transport, InProcessQueue):
            self.transport.enqueue(task, delay_s=delay_seconds)
        else:
            self.transport.enqueue(
                task.task_id, json.dumps(task.payload, allow_nan=False).encode(),
                f"/tasks/{task.kind}", delay_s=delay_seconds, deadline_s=TASK_DEADLINE_S,
            )
