"""Firestore-emulator and local-blob fixtures for the native eval run path."""

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from google.cloud import firestore
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_engine import Route, fixture_transcript

from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.eval_cells import EvalCell, RouteSnapshot
from onolys_eval_backend.eval_sessions import SessionSource, ensure_session
from onolys_eval_backend.repository import FirestoreEvalRepository
from onolys_eval_backend.services import EvalServices
from onolys_eval_backend.storage import Bucket


@pytest.fixture
def native_services(tmp_path):
    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        pytest.skip("Firestore emulator required")
    blobs = LocalBlobStore(tmp_path / "blobs")
    client = firestore.Client(project="demo-test")
    repository = FirestoreEvalRepository(client, blobs)
    collections = (repository.sessions, repository.cells, repository.runs, repository.uploads)
    before = {collection.path: {doc.id for doc in collection.stream()} for collection in collections}
    env = {
        "ENV": "test", "GCP_PROJECT": "demo-test", "REGION": "europe-west1",
        "AUTH_PROJECT": "demo-test", "EVAL_ALLOWED_EMAILS": "allowed@example.test",
        "AUDIO_BUCKET": "", "DATASETS_BUCKET": "datasets-test", "UID_HMAC_KEY": "test-key",
        "TASKS_QUEUE": "eval", "TASKS_SA": "tasks@demo-test.iam.gserviceaccount.com",
        "SERVICE_URL": "https://backend.example", "WORKER_URL": "https://worker.example",
        "DEFAULT_PRESET": "configured-prod",
        "ROUTES_FILE": str(Path(__file__).parents[2] / "config/staging/routes.yaml"),
    }
    services = EvalServices(
        EvalConfig.from_env(env), blobs=blobs, repository=repository,
        datasets=Bucket(LocalBlobStore(tmp_path / "datasets")),
    )
    yield services
    for collection in collections:
        for doc in collection.stream():
            if doc.id not in before[collection.path]:
                doc.reference.delete()
    client.close()


def source(services, **overrides):
    data = fixture_transcript("miti").model_dump(mode="json")
    for turn in data["turns"]:
        turn["role"] = "clinician" if turn["speaker"] == "A" else "client"
    path = f"datasets/{uuid4().hex}/transcript.json"
    services.datasets.write_json(path, data)
    return SessionSource(**{
        "dataset_id": "synthetic", "dataset_session_id": "one", "source": "dataset",
        "title": "Synthetic session", "transcript_path": path, "gold_path": None,
        "change_goal": uuid4().hex, "coded_span": None, **overrides,
    })


def create_cell(services, **overrides):
    sid = ensure_session(services, source(services))
    group = uuid4().hex
    services.repository.create_group(group, {
        "created_at": datetime.now(UTC).isoformat(), "status": "running", "tick_seq": 1,
    })
    cell = EvalCell(**{
        "cell_id": uuid4().hex, "eval_run_id": group, "sid": sid, "engine": "miti",
        "combo_key": "fixture", "repeat": 0, "git_sha": "test-sha",
        "route_snapshot": RouteSnapshot(route=Route(litellm_id="openai/fixture")),
        **overrides,
    })
    assert services.repository.create_cell(cell)
    return cell
