"""Internal task routes: Google-signed task identity, audience and upstream failures."""

import pytest
from fastapi.testclient import TestClient
from google.auth import exceptions
from helpers.app import AUTH, ENV, TASK_CLAIMS, client
from onolys_api.auth import GoogleInvokerVerifier

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig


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
