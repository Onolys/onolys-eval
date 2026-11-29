"""Run creation rejects bad input before any write."""

import pytest
from helpers.app import client
from helpers.runs import queued, saved_upload, start


@pytest.mark.parametrize(
    "overrides",
    [
        {"engines": ["unknown"]},
        {"selection": {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["xhigh"]}},
        {"repeats": 2},
        {"input": {"dataset_id": "synthetic", "session_ids": ["missing"]}},
        {"coded_span": {"start_turn": 0, "end_turn": 1}},
        {"engines": ["miti", "miti"]},
    ],
)
def test_bad_selection_never_writes(services, overrides):
    before = (services.audio_bucket.list(""), services.datasets.list(""))
    response = start(client(services=services), **overrides)
    assert response.status_code == 422
    assert services.repository.list_runs() == {} and queued(services) == []
    assert (services.audio_bucket.list(""), services.datasets.list("")) == before


def test_firestore_batch_capacity_checked_before_writes(services):
    from helpers.app import ENV

    from onolys_eval_backend.config import EvalConfig
    from onolys_eval_backend.runs.create import create_run
    from onolys_eval_backend.runs.models import RunRequest

    body = RunRequest.model_validate(
        {
            "input": {"dataset_id": "synthetic", "session_ids": [f"s-{i}" for i in range(500)]},
            "engines": ["human"],
            "selection": {},
            "repeats": 1,
        }
    )
    before = services.datasets.list("")
    with pytest.raises(ValueError, match="maximum is 499"):
        create_run(services, EvalConfig(**ENV), body, "alice@example.com")
    assert services.repository.list_runs() == {} and services.datasets.list("") == before


def test_explicit_human_without_gold_is_422_without_orphans(services):
    services.datasets.delete("datasets/synthetic/one/gold.json")
    before = services.audio_bucket.list("")
    response = start(client(services=services), engines=["human", "miti"])
    assert response.status_code == 422 and "gold" in response.text
    assert services.repository.list_runs() == {} and queued(services) == []
    assert services.audio_bucket.list("") == before


def test_oneshot_without_change_goal_is_422_before_writes(services):
    # B15: an empty goal would fail every one-shot cell at execution.
    saved_upload(services)
    services.repository.update_upload("saved", {"change_goal": ""})
    before = services.audio_bucket.list("")
    response = start(client(services=services), input={"upload_id": "saved"}, engines=["oneshot-single"])
    assert response.status_code == 422 and "change goal" in response.text
    assert services.repository.list_runs() == {} and services.audio_bucket.list("") == before
