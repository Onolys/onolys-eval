"""Bind local delivery to the same trusted handlers used by authenticated task routes."""

import asyncio
import inspect

from fastapi import HTTPException
from google.api_core.exceptions import GoogleAPICallError

from onolys_eval_backend.cell_worker import CellTask


def bind_local_tasks(services):
    from onolys_eval_backend.eval_delete import dispatch_delete
    from onolys_eval_backend.scheduler.tasks import dispatch_sweep, dispatch_tick
    from onolys_eval_backend.uploads.transcribe import dispatch_transcribe

    bind = getattr(getattr(services, "queue", None), "bind", None)
    if bind is None:
        return
    handlers = {
        "cell": lambda body: services.worker.execute(CellTask.model_validate(body).cell_id),
        "tick": lambda body: dispatch_tick(services, body),
        "delete": lambda body: dispatch_delete(services, body),
        "sweep": lambda body: dispatch_sweep(services, body),
        "transcribe": lambda body: dispatch_transcribe(services, body),
    }

    def deliver(task, retry):
        try:
            result = handlers[task.kind](task.payload)
            if inspect.isawaitable(result):
                result = asyncio.run(result)
            return 503 if result == "busy" else 200
        except HTTPException as error:
            return error.status_code
        except GoogleAPICallError:
            return 503

    bind(deliver)
