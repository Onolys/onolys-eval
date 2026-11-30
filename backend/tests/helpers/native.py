"""Firestore-emulator and local-blob fixtures for the native eval run path."""

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from compare.data import load_scenario
from google.cloud import firestore
from helpers.compare_edits import delete_seeded, unique_id
from helpers.compare_seed import seed
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_engine import Route, fixture_transcript

from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.eval_cells import EvalCell, RouteSnapshot
from onolys_eval_backend.eval_sessions import SessionSource, ensure_session
from onolys_eval_backend.repository.firestore import FirestoreEvalRepository
from onolys_eval_backend.services import EvalServices
from onolys_eval_backend.storage import write_json


def firestore_services(root: Path, *, project="demo-test"):
    """Services over the Firestore emulator and local blob folders under `root`."""
    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        pytest.skip("Firestore emulator required")
    blobs = LocalBlobStore(root / "blobs")
    client = firestore.Client(project=project)
    repository = FirestoreEvalRepository(client, blobs)
    env = {
        "ENV": "test", "GCP_PROJECT": project, "REGION": "europe-west1",
        "AUTH_PROJECT": "demo-test", "ALLOWED_EMAILS": "allowed@example.test",
        "AUDIO_BUCKET": "", "DATASETS_BUCKET": "datasets-test", "UID_HMAC_KEY": "test-key",
        "TASKS_QUEUE": "eval", "TASKS_SA": "tasks@demo-test.iam.gserviceaccount.com",
        "SERVICE_URL": "https://backend.example", "WORKER_URL": "https://worker.example",
        "TASKS_OIDC_AUDIENCE": "https://worker.example",
        "DEFAULT_PRESET": "configured-prod",
        "ROUTES_FILE": str(Path(__file__).parents[3] / "config/staging/routes.yaml"),
    }
    services = EvalServices(
        EvalConfig(**env), blobs=blobs, repository=repository,
        datasets=LocalBlobStore(root / "datasets"),
    )
    return services, client


def remember_documents(repository):
    """Return a function that deletes every document written after this call, in every collection."""
    collections = (repository.sessions, repository.cells, repository.runs, repository.uploads)
    before = {collection.id: {doc.id for doc in collection.stream()} for collection in collections}

    def forget():
        for collection in collections:
            for doc in collection.stream():
                if doc.id not in before[collection.id]:
                    doc.reference.delete()

    return forget


@pytest.fixture
def native_services(tmp_path):
    services, client = firestore_services(tmp_path)
    repository = services.repository
    forget = remember_documents(repository)
    yield services
    forget()
    client.close()


class CompareWorld:
    """Synthetic compare scenarios written into one emulator-backed store.

    `shared` seeds each scenario once and is for tests that only read it; `seed` writes a fresh
    copy under its own eval run id for tests that change the stored data."""

    def __init__(self, services):
        self.services, self._shared, self._seeded = services, {}, []

    def seed(self, scenario, *, with_gold=True):
        # A change goal of its own keeps the imported sessions apart from every other copy.
        scenario = {**scenario, "change_goal": f"{scenario['change_goal']} {uuid4().hex}"}
        seeded = seed(self.services, scenario, eval_run_id=unique_id(scenario),
                      with_gold=with_gold)
        self._seeded.append(seeded)
        return seeded

    def shared(self, name, *, with_gold=True):
        if (name, with_gold) not in self._shared:
            scenario = load_scenario(name)
            run_id = scenario["eval_run_id"] + ("" if with_gold else "-no-gold")
            seeded = seed(self.services, scenario, eval_run_id=run_id, with_gold=with_gold)
            self._shared[name, with_gold] = seeded
            self._seeded.append(seeded)
        return self._shared[name, with_gold]

    def close(self):
        for seeded in self._seeded:
            delete_seeded(seeded)


@pytest.fixture(scope="session")
def compare_world(tmp_path_factory):
    # Read-only compare scenarios are expensive to seed. A separate namespace keeps their
    # active runs and provider slots out of the scheduler and recovery tests.
    services, client = firestore_services(tmp_path_factory.mktemp("compare"),
                                          project="demo-test-compare")
    world = CompareWorld(services)
    yield world
    world.close()
    client.close()


@pytest.fixture
def isolated_world(tmp_path):
    services, client = firestore_services(tmp_path)
    world = CompareWorld(services)
    yield world
    world.close()
    client.close()


def source(services, **overrides):
    data = fixture_transcript("miti").model_dump(mode="json")
    for turn in data["turns"]:
        turn["role"] = "clinician" if turn["speaker"] == "A" else "client"
    path = f"datasets/{uuid4().hex}/transcript.json"
    write_json(services.datasets, path, data)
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
    assert services.repository._insert_cell(cell)
    return cell


def manifest():
    return {
        "dataset_id": "synthetic", "title": "Synthetic", "license_note": "Test only",
        "source_page": "https://example.org", "miti_version": "4.2.1",
        "source_media": ["video", "transcript"], "transcript_origin": "human",
        "labels_summary": "MITI counts", "overlaps_with": [{"dataset_id": "other", "note": "Shared"}],
        "sessions": [{"session_id": "one", "title": "One",
                      "coded_url": "https://example.org/coded.pdf",
                      "uncoded_url": "https://example.org/uncoded.pdf",
                      "clinician_labels": ["I"], "code_header": "Code",
                      "change_goal": "Test goal", "change_goal_source": "curated",
                      "coded_span": {"start_turn": 0, "end_turn": 4}, "notes": "Synthetic"}],
    }
