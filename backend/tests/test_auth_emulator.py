"""Real Firebase tokens exercise the public user gate independently of task OIDC."""

import os
from types import SimpleNamespace
from uuid import uuid4

import firebase_admin
import pytest
import requests
from fastapi.testclient import TestClient
from firebase_admin import auth
from onolys_api.auth import GoogleInvokerVerifier

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig

pytestmark = pytest.mark.emulator


@pytest.fixture
def emulator_user():
    host = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST")
    if not host:
        pytest.skip("Start the Firebase Auth emulator to run this test")
    project = "demo-test"
    app = firebase_admin.initialize_app(
        options={"projectId": project}, name=f"auth-test-{uuid4().hex}"
    )
    users = []

    def sign_in(*, verified=True, email=None):
        user = auth.create_user(
            email=email or f"{uuid4().hex}@example.test",
            email_verified=verified,
            password="emulator-test-password",
            app=app,
        )
        users.append(user.uid)
        response = requests.post(
            f"http://{host}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword",
            params={"key": "fake-api-key"},
            json={
                "email": user.email,
                "password": "emulator-test-password",
                "returnSecureToken": True,
            },
            timeout=5,
        )
        response.raise_for_status()
        return user.email, response.json()["idToken"]

    yield project, sign_in
    for uid in users:
        auth.delete_user(uid, app=app)
    firebase_admin.delete_app(app)


def _client(project, email, **kwargs):
    return TestClient(create_app(EvalConfig(**{
        "ENV": "staging",
        "GCP_PROJECT": "different-data-project",
        "AUTH_PROJECT": project,
        "EVAL_ALLOWED_EMAILS": email,
        "DATASETS_BUCKET": "datasets-test",
        "AUDIO_BUCKET": "audio-test",
        "REGION": "europe-west1",
        "WORKER_URL": "https://worker.example",
        "TASKS_OIDC_AUDIENCE": "https://worker.example",
        "UID_HMAC_KEY": "test-hmac-key",
        "TASKS_QUEUE": "projects/test/locations/europe-west1/queues/eval-runs",
        "TASKS_SA": "tasks@test.iam.gserviceaccount.com",
        "SERVICE_URL": "https://eval.example",
        "DEFAULT_PRESET": "configured-prod",
        "ROUTES_FILE": "/config/routes.yaml",
    }), **kwargs))


def test_verified_allowed_firebase_user_can_access_public_api(emulator_user):
    project, sign_in = emulator_user
    email, token = sign_in()
    with _client(project, email) as client:
        response = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("case, status, code", [
    ("malformed", 401, "unauthenticated"),
    ("unverified", 403, "email_unverified"),
    ("not_allowlisted", 403, "not_allowlisted"),
    ("foreign_project", 401, "unauthenticated"),
])
def test_firebase_user_denials_keep_http_contract(emulator_user, case, status, code):
    project, sign_in = emulator_user
    email, token = sign_in(verified=case != "unverified")
    if case == "malformed":
        token = "malformed-token"
    if case == "not_allowlisted":
        email = "someone-else@example.test"
    if case == "foreign_project":
        project = "demo-foreign-auth"
    with _client(project, email) as client:
        response = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"


def test_firebase_user_cannot_enter_google_task_gate(emulator_user):
    project, sign_in = emulator_user
    email, token = sign_in()
    task_verifier = GoogleInvokerVerifier(
        "https://eval.example", "tasks@test.iam.gserviceaccount.com",
        request=lambda *args, **kwargs: SimpleNamespace(status=200, data=b"{}"),
    )
    with _client(project, email, task_verifier=task_verifier) as client:
        response = client.post(
            "/tasks/tick", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 401
