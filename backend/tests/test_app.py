"""Auth boundary tests exercise the actual ASGI middleware, without cloud access."""

import pytest
from fastapi.testclient import TestClient
from google.auth import exceptions
from onolys_api.auth import EmailNotVerified, GoogleInvokerVerifier, InvalidToken
from onolys_api.errors import ApiError
from pydantic import ValidationError

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig

ENV = {
    "ENV": "staging",
    "GCP_PROJECT": "onolys-test",
    "EVAL_ALLOWED_EMAILS": "Alice@Example.com",
    "CORS_ORIGINS": "https://eval.example",
    "DATASETS_BUCKET": "datasets-test",
    "AUDIO_BUCKET": "audio-eval-test",
    "REGION": "europe-west1",
    "WORKER_URL": "https://worker.example",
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


@pytest.mark.parametrize("path", ["/v1/me", "/healthz", "/v1/missing", "/docs"])
def test_anonymous_is_401(path):
    assert client().get(path).status_code == 401


def test_non_allowlisted_is_403():
    response = client(claims={"email": "outsider@example.com", "email_verified": True}).get(
        "/v1/me", headers=AUTH
    )
    assert response.status_code == 403
    assert response.json()["error"]["message"] == "Not allowed."
    assert response.json()["error"]["code"] == "not_allowlisted"


def test_unverified_email_is_403():
    response = client(claims={"email": "alice@example.com", "email_verified": False}).get(
        "/v1/me", headers=AUTH
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_unverified"


def test_invalid_token_is_401():
    response = client().get("/v1/me", headers={"Authorization": "Bearer bad"})
    assert response.status_code == 401


def test_cert_outage_is_503():
    class Down:
        def verify_claims(self, token):
            raise ApiError.of(503, "upstream_unavailable", "Service temporarily unavailable.")

    app = create_app(EvalConfig(**ENV), verifier=Down(), task_verifier=Verifier(TASK_CLAIMS))
    assert TestClient(app).get("/v1/me", headers=AUTH).status_code == 503


def test_email_is_matched_case_insensitively_and_recorded():
    seen = []
    app = create_app(
        EvalConfig(**ENV),
        verifier=Verifier({"email": " ALICE@example.com ", "email_verified": True}),
        task_verifier=Verifier(TASK_CLAIMS),
    )

    @app.get("/v1/whoami")
    async def whoami(request: __import__("fastapi").Request):
        seen.append(request.state.user_email)
        return {}

    assert TestClient(app).get("/v1/whoami", headers=AUTH).status_code == 200
    assert seen == ["alice@example.com"]


def test_allowed_me_and_health():
    with client() as c:
        assert c.get("/v1/me", headers=AUTH).json() == {"status": "ok"}
        assert c.get("/healthz", headers=AUTH).json() == {"status": "ok"}


@pytest.mark.parametrize(
    "env",
    [
        {"EVAL_ALLOWED_EMAILS": ""},
        {"EVAL_ALLOWED_EMAILS": " , "},
        {"GCP_PROJECT": "", "AUTH_PROJECT": ""},
    ],
)
def test_unsafe_auth_config_fails_at_creation(env):
    with pytest.raises(ValidationError):
        create_app(EvalConfig(**{**ENV, **env}))


def test_auth_is_always_on_even_locally():
    app = create_app(EvalConfig(**{**ENV, "ENV": "local"}), verifier=Verifier({}))
    assert TestClient(app).get("/v1/me").status_code == 401
    assert app.state.config.allowed_emails == frozenset({"alice@example.com"})


def test_auth_project_falls_back_to_gcp_project():
    assert create_app(EvalConfig(**ENV)).state.config.auth_project == "onolys-test"
    assert create_app(EvalConfig(**{**ENV, "AUTH_PROJECT": "idp-proj"})).state.config.auth_project == "idp-proj"


@pytest.mark.parametrize("route", ["unit", "transcribe", "unknown"])
def test_internal_requires_token_even_with_cloudtasks_headers(route):
    response = client().post(
        f"/tasks/{route}", headers={"X-CloudTasks-TaskName": "trusted-looking"}
    )
    assert response.status_code == 401


def test_internal_invalid_token():
    assert (
        client().post("/tasks/tick", headers={"Authorization": "Bearer bad"}).status_code
        == 401
    )


@pytest.mark.parametrize("route,status", [("tick", 422), ("delete", 422), ("transcribe", 422)])
def test_task_identity_passes_without_allowlist_membership(route, status):
    assert client().post(f"/tasks/{route}", headers=AUTH).status_code == status


def test_task_identity_cannot_access_public_api():
    assert client(claims=TASK_CLAIMS).get("/v1/me", headers=AUTH).status_code == 403


def test_internal_prefix_cannot_bypass_public_auth():
    assert client().get("/tasks-spoof").status_code == 401


def test_cors_outermost_for_preflight_and_denials():
    with client() as c:
        response = c.options(
            "/v1/me",
            headers={
                "Origin": "https://eval.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert response.status_code == 200
        for path in ("/v1/me", "/tasks/tick"):
            response = c.get(path, headers={"Origin": "https://eval.example"})
            assert response.status_code == 401
            assert response.headers["access-control-allow-origin"] == "https://eval.example"


@pytest.mark.parametrize("origin", ["*", "https://*.example", "null"])
def test_unsafe_cors_rejected(origin):
    with pytest.raises(ValidationError):
        create_app(EvalConfig(**{**ENV, "CORS_ORIGINS": origin}))


def test_config_and_injected_services():
    services = object()
    app = create_app(EvalConfig(**ENV), services=services)
    config = app.state.config
    assert isinstance(config, EvalConfig)
    assert config.datasets_bucket == ENV["DATASETS_BUCKET"]
    assert config.tasks_queue == ENV["TASKS_QUEUE"]
    assert config.tasks_sa == ENV["TASKS_SA"]
    assert config.task_audience == ENV["WORKER_URL"]
    assert config.service_url == ENV["SERVICE_URL"]
    assert config.prod_engine == "miti"
    assert config.default_preset == "configured-prod"
    assert config.routes_file == "/config/routes.yaml"
    assert app.state.services is services


@pytest.mark.parametrize(
    "field",
    [
        "DATASETS_BUCKET",
        "TASKS_QUEUE",
        "TASKS_SA",
        "SERVICE_URL",
        "WORKER_URL",
        "AUDIO_BUCKET",
        "UID_HMAC_KEY",
        "DEFAULT_PRESET",
        "ROUTES_FILE",
    ],
)
def test_missing_required_config_fails(field):
    with pytest.raises(ValidationError):
        create_app(EvalConfig(**{**ENV, field: " "}))


@pytest.fixture(scope="module")
def task_keys():
    import time

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import crypt, jwt

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signer = crypt.RSASigner.from_string(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
        "current",
    )
    cert = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )

    def mint(kid="current", **overrides):
        now = int(time.time())
        return jwt.encode(
            signer, {**TASK_CLAIMS, "iat": now, "exp": now + 600, **overrides}, key_id=kid
        ).decode()

    return mint, cert


def test_task_gate_checks_google_signature_and_claims(task_keys):
    import json
    from types import SimpleNamespace

    mint, cert = task_keys

    def request(url, **kwargs):
        return SimpleNamespace(status=200, data=json.dumps({"current": cert}).encode())

    verifier = GoogleInvokerVerifier(ENV["WORKER_URL"], ENV["TASKS_SA"], request=request)
    with TestClient(create_app(EvalConfig(**ENV), task_verifier=verifier)) as c:
        def post(token):
            return c.post("/tasks/tick", headers={"Authorization": f"Bearer {token}"})

        assert post(mint()).status_code == 422  # authenticated, then the route rejects the body
        for overrides in (
            {"aud": "another-service"}, {"iss": "another-issuer"}, {"iat": 1, "exp": 2},
            {"email": "other@test.iam.gserviceaccount.com"}, {"email_verified": False},
        ):
            assert post(mint(**overrides)).status_code == 401
        assert post(mint("unknown-key")).status_code == 401
        header_and_payload, signature = mint().rsplit(".", 1)
        tampered = ("A" if signature[0] != "A" else "B") + signature[1:]
        assert post(f"{header_and_payload}.{tampered}").status_code == 401


def test_task_gate_upstream_failure_is_not_an_auth_bypass(task_keys):
    def unavailable(*args, **kwargs):
        raise exceptions.TransportError("certificate service unavailable")

    verifier = GoogleInvokerVerifier(ENV["WORKER_URL"], ENV["TASKS_SA"], request=unavailable)
    with TestClient(create_app(EvalConfig(**ENV), task_verifier=verifier)) as c:
        response = c.post("/tasks/tick", headers={"Authorization": f"Bearer {task_keys[0]()}"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "upstream_unavailable"


def test_task_verification_runs_outside_event_loop():
    import asyncio
    import threading

    from onolys_eval_backend.auth import EvalAuthMiddleware

    async def exercise():
        loop_thread = threading.get_ident()
        reached = []

        class Verifier:
            def verify(self, token):
                assert threading.get_ident() != loop_thread
                return ENV["TASKS_SA"]

        async def app(scope, receive, send):
            reached.append(True)

        middleware = EvalAuthMiddleware(app, EvalConfig(**ENV), task_verifier=Verifier())
        await middleware(
            {
                "type": "http",
                "path": "/tasks/tick",
                "headers": [(b"authorization", b"Bearer valid")],
            },
            None,
            None,
        )
        assert reached == [True]

    asyncio.run(exercise())


def test_explicit_task_audience_configuration():
    app = create_app(EvalConfig(**{**ENV, "TASKS_OIDC_AUDIENCE": "https://explicit-audience.example"}))
    assert app.state.config.task_audience == "https://explicit-audience.example"


def test_allowlist_middleware_refuses_empty_set():
    from onolys_eval_backend.allowlist import AllowlistMiddleware

    with pytest.raises(ValueError):
        AllowlistMiddleware(lambda *a: None, Verifier({}), frozenset())


def test_eval_config_defaults_and_overrides():
    config = EvalConfig(**ENV)
    assert (config.max_per_provider, config.internal_retries) == (2, 1)
    assert (config.router_allowed_fails, config.router_cooldown_s) == (5, 30)
    assert config.audio_bucket == ENV["AUDIO_BUCKET"]
    over = EvalConfig(**{
        **ENV, "EVAL_MAX_PER_PROVIDER": "3", "EVAL_INTERNAL_RETRIES": "0",
        "EVAL_ROUTER_ALLOWED_FAILS": "2", "EVAL_ROUTER_COOLDOWN_S": "60",
    })
    assert (over.max_per_provider, over.internal_retries) == (3, 0)
    assert (over.router_allowed_fails, over.router_cooldown_s) == (2, 60)


def test_audio_bucket_fails_closed_without_falling_back_to_datasets():
    with pytest.raises(ValidationError, match="AUDIO_BUCKET"):
        EvalConfig(**{**ENV, "AUDIO_BUCKET": ""})


@pytest.mark.parametrize("bad", ["0", "x"])
def test_eval_config_bad_numbers_fail(bad):
    with pytest.raises(ValidationError):
        EvalConfig(**{**ENV, "EVAL_MAX_PER_PROVIDER": bad})


def test_app_constructs_without_provider_credentials(monkeypatch):
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert create_app(EvalConfig(**ENV)).state.config.auth_project == ENV["GCP_PROJECT"]


def test_services_accept_native_store_and_shared_blob_injection(tmp_path):
    from onolys_api.data.local_blobs import LocalBlobStore

    from onolys_eval_backend.services import EvalServices

    blobs, repository, queue = LocalBlobStore(tmp_path), object(), object()
    services = EvalServices(EvalConfig(**ENV), blobs=blobs, repository=repository, queue=queue)
    assert services.blobs is blobs and services.queue is queue
    assert services.repository is repository
