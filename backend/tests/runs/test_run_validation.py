"""Run creation rejects bad input before any write."""

import pytest
from helpers.app import client
from helpers.runs import SEL1, SEL2, SELECTION_JEV, queued, saved_upload, start


@pytest.mark.parametrize(
    "overrides",
    [
        {"engines": ["unknown"]},
        {"engines": ["human", "miti"]},
        {"selection": {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["xhigh"]}},
        {"repeats": 2},
        {"input": {"dataset_id": "synthetic", "session_ids": ["missing"]}},
        {"coded_span": {"start_turn": 0, "end_turn": 1}},
        {"engines": ["miti", "miti"]},
    ],
)
def test_bad_selection_never_writes(services, overrides):
    before = (services.audio_bucket.list_keys(""), services.datasets.list_keys(""))
    response = start(client(services=services), **overrides)
    assert response.status_code == 422
    assert services.repository.list_runs() == {} and queued(services) == []
    assert (services.audio_bucket.list_keys(""), services.datasets.list_keys("")) == before


@pytest.mark.parametrize(
    "selection, count", [(SEL1, 500), (SEL2, 250)],
    ids=["per-run-cap", "total-launch-cap"],
)
def test_exceeding_units_cap_creates_no_runs_sessions_blobs_or_ticks(services, selection, count):
    before = sorted(services.blobs.list_keys(""))
    response = start(
        client(services=services),
        input={"dataset_id": "synthetic", "session_ids": [f"s-{i}" for i in range(count)]},
        selection=selection,
    )
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Run has 500 units; the maximum is 499. Remove sessions, combos or repeats."
    )
    assert services.repository.list_runs() == {} and queued(services) == []
    assert list(services.repository.sessions.stream()) == []
    assert sorted(services.blobs.list_keys("")) == before


def test_oneshot_without_change_goal_is_422_before_writes(services):
    # B15: an empty goal would fail every one-shot cell at execution.
    saved_upload(services)
    services.repository.update_upload("saved", {"change_goal": ""})
    before = services.audio_bucket.list_keys("")
    response = start(client(services=services), input={"upload_id": "saved"}, engines=["oneshot-single"])
    assert response.status_code == 422 and "change goal" in response.text
    assert services.repository.list_runs() == {} and services.audio_bucket.list_keys("") == before


@pytest.mark.parametrize(
    "engines, selection, engine, model",
    [
        (["miti-jev"], SEL1, "miti-jev", "claude"),
        (["miti"], SELECTION_JEV, "miti", "typesafe"),
        (["miti", "miti-jev"], SEL1, "miti-jev", "claude"),
        (
            ["miti"],
            {"models": ["claude", "typesafe"],
             "tiers": ["claude-sonnet-5-5", "jev-1.14.0"], "efforts": ["low"]},
            "miti",
            "typesafe",
        ),
    ],
    ids=["classifier-with-chat", "chat-with-classifier", "mixed-engines", "dropped-model"],
)
def test_model_kind_mismatch_rejects_whole_launch_before_writes(
    services, engines, selection, engine, model,
):
    before = (services.blobs.list_keys(""), services.datasets.list_keys(""))
    response = start(client(services=services), engines=engines, selection=selection)
    assert response.status_code == 422, response.text
    assert response.json()["error"] == {
        "code": "model_kind_mismatch",
        "message": f"Evaluation {engine!r} cannot use model {model!r}.",
        "engine": engine,
        "model": model,
    }
    assert services.repository.list_runs() == {} and queued(services) == []
    assert list(services.repository.sessions.stream()) == []
    assert (services.blobs.list_keys(""), services.datasets.list_keys("")) == before
