"""Shared app, auth and client builders for the HTTP tests."""

from fastapi.testclient import TestClient
from onolys_api.auth import EmailNotVerified, InvalidToken

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig

ENV = {
    "ENV": "staging",
    "GCP_PROJECT": "onolys-test",
    "AUTH_PROJECT": "onolys-test",
    "EVAL_ALLOWED_EMAILS": "Alice@Example.com",
    "CORS_ORIGINS": "https://eval.example",
    "DATASETS_BUCKET": "datasets-test",
    "AUDIO_BUCKET": "audio-eval-test",
    "REGION": "europe-west1",
    "WORKER_URL": "https://worker.example",
    "TASKS_OIDC_AUDIENCE": "https://worker.example",
    "UID_HMAC_KEY": "test-hmac-key",
    "TASKS_QUEUE": "projects/test/locations/europe-west1/queues/eval-runs",
    "TASKS_SA": "tasks@onolys-test.iam.gserviceaccount.com",
    "SERVICE_URL": "https://eval-backend.example",
    "PROD_ENGINE": "miti",
    "DEFAULT_PRESET": "configured-prod",
    "ROUTES_FILE": "/config/routes.yaml",
}


TASK_CLAIMS = {
    "iss": "https://accounts.google.com",
    "aud": ENV["WORKER_URL"],
    "email": ENV["TASKS_SA"],
    "email_verified": True,
}


class Verifier:
    """Fake of both verifiers: `verify` (task OIDC) and the prod `verify_claims` (user ID token)."""

    def __init__(self, claims):
        self.claims = claims

    def verify(self, token):
        if token != "valid":
            raise InvalidToken
        return ENV["TASKS_SA"]

    def verify_claims(self, token):
        if token != "valid":
            raise InvalidToken
        if self.claims.get("email_verified") is not True:
            raise EmailNotVerified
        return self.claims


def client(*, claims=None, **kwargs):
    return TestClient(
        create_app(
            EvalConfig(**ENV),
            verifier=Verifier(claims or {"email": "alice@example.com", "email_verified": True}),
            task_verifier=Verifier(TASK_CLAIMS),
            **kwargs,
        )
    )


AUTH = {"Authorization": "Bearer valid"}
