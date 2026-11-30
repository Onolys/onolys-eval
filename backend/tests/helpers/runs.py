"""Run-creation fixtures and request builders shared by the run, read and catalog tests."""

import os
from pathlib import Path

import pytest
from helpers.app import AUTH
from helpers.native import manifest
from helpers.uploads import gold, transcript
from onolys_engine import load_models, load_registry

from onolys_eval_backend.storage import write_json

REPO_CONFIG = Path(__file__).parents[3] / "config"


@pytest.fixture
def eval_routes(tmp_path, monkeypatch):
    """Real route/model files (the worker's drift check reads them) plus the test preset names."""
    text = (REPO_CONFIG / "staging" / "routes.yaml").read_text()
    extra = "presets:\n  configured-prod:\n    routes: {}\n"
    assert "presets:\n" in text
    path = tmp_path / "routes.yaml"
    path.write_text(text.replace("presets:\n", extra, 1))
    monkeypatch.setenv("ROUTES_FILE", str(path))
    monkeypatch.setenv("MODELS_FILE", str(REPO_CONFIG / "models.yaml"))


@pytest.fixture
def services(native_services, eval_routes):
    return configure_services(native_services)


def configure_services(s):
    path = Path(os.environ["ROUTES_FILE"])
    s.config = s.config.model_copy(update={"routes_file": str(path)})
    s.routes = load_registry(path, env={})
    s.models = load_models(REPO_CONFIG / "models.yaml")
    s.enqueue_calls = []
    enqueue = s.queue.enqueue

    def record(kind, payload, *, delay_seconds=0, task_id=None):
        before = len(s.queue.transport.pending)
        enqueue(kind, payload, delay_seconds=delay_seconds, task_id=task_id)
        if len(s.queue.transport.pending) > before:
            s.enqueue_calls.append({"kind": kind, "payload": dict(payload),
                                    "delay_seconds": delay_seconds})

    s.queue.enqueue = record
    selected = manifest()
    selected["sessions"][0]["coded_span"]["end_turn"] = 2
    write_json(s.datasets, "datasets/synthetic/manifest.json", selected)
    write_json(s.datasets, "datasets/synthetic/one/transcript.json", transcript())
    write_json(s.datasets, "datasets/synthetic/one/gold.json", gold())
    return s


def queued(services):
    return services.enqueue_calls


SEL1 = {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["low"]}


SEL2 = {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["low", "high"]}


SELECTION_JEV = {"models": ["typesafe"], "tiers": ["jev-1.14.0"], "efforts": ["none"]}


def start(c, **overrides):
    return c.post(
        "/v1/runs",
        headers=AUTH,
        json={
            "input": {"dataset_id": "synthetic", "session_ids": ["one"]},
            "engines": ["miti"],
            "selection": SEL1,
            "repeats": 1,
            **overrides,
        },
    )


def saved_upload(services, *, ready=True, has_gold=False):
    write_json(services.audio_bucket, "uploads/saved/transcript.json", transcript())
    if has_gold:
        write_json(services.audio_bucket, "uploads/saved/gold.json", gold())
    services.repository.create_upload(
        "saved",
        {
            "status": "ready" if ready else "awaiting_speakers",
            "has_gold": has_gold,
            "transcript_path": "uploads/saved/transcript.json",
            "gold_path": "uploads/saved/gold.json",
            "change_goal": "saved goal",
            "language": "en",
            "coded_span": {"start_turn": 0, "end_turn": 2},
        },
    )
