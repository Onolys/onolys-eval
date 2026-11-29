"""Task queue: Cloud Tasks request shape and local delivery."""

import json
from datetime import UTC, datetime

from helpers.uploads import local_queue

from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.queue import TaskQueue


def test_cloud_queue_oidc_json_deadline_and_schedule():
    from unittest.mock import MagicMock

    from helpers.app import ENV

    sdk = MagicMock()
    queue = TaskQueue(EvalConfig(**ENV), client=sdk)
    before = datetime.now(UTC).timestamp()
    queue.enqueue("transcribe", {"upload_id": "one"}, delay_seconds=15)
    after = datetime.now(UTC).timestamp()
    call = sdk.create_task.call_args.kwargs["request"]
    assert call["parent"] == ENV["TASKS_QUEUE"]
    task = call["task"]
    assert task["http_request"]["url"] == ENV["WORKER_URL"] + "/tasks/transcribe"
    assert json.loads(task["http_request"]["body"]) == {"upload_id": "one"}
    assert task["http_request"]["oidc_token"] == {
        "service_account_email": ENV["TASKS_SA"], "audience": ENV["WORKER_URL"],
    }
    assert task["dispatch_deadline"].seconds == 900
    assert before + 15 <= task["schedule_time"].ToDatetime(tzinfo=UTC).timestamp() <= after + 15


def _queue_calls(tasks_queue):
    from unittest.mock import MagicMock

    from helpers.app import ENV

    sdk = MagicMock()
    sdk.queue_path.return_value = f"projects/onolys-test/locations/europe-west1/queues/{tasks_queue}"
    config = EvalConfig(**{**ENV, "TASKS_QUEUE": tasks_queue})
    queue = TaskQueue(config, client=sdk)
    queue.enqueue("tick", {"eval_run_id": "r", "n": 1}, task_id="r-tick-1")
    return sdk.create_task.call_args.kwargs["request"], config


def test_cloud_queue_bare_name_expands_to_full_path():
    call, config = _queue_calls("steps-eval")
    full = f"projects/{config.project}/locations/{config.region}/queues/steps-eval"
    assert call["parent"] == full
    assert call["task"]["name"] == f"{full}/tasks/r-tick-1"


def test_cloud_queue_full_path_is_used_unchanged():
    full = "projects/p/locations/europe-west1/queues/q"
    call, _ = _queue_calls(full)
    assert call["parent"] == full
    assert call["task"]["name"] == f"{full}/tasks/r-tick-1"


def test_shared_local_queue_detaches_enqueued_payload():
    queue = local_queue()
    payload = {"upload_id": "first"}
    queue.enqueue("transcribe", payload, delay_seconds=15)
    payload["upload_id"] = "changed"
    assert queue.transport.pending[0].payload == {"upload_id": "first"}
