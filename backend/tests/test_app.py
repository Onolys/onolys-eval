"""App construction: CORS, injected services and configuration."""

import re
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts
from helpers.app import ENV, client
from pydantic import ValidationError

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig


def test_api_reference_matches_registered_routes():
    app = create_app(EvalConfig(**ENV))
    reference_path = Path(__file__).resolve().parents[2] / "docs/reference/backend-api.md"
    documented = set(re.findall(
        r"^\| `([A-Z]+)` \| `(/[^ `]+)` \|",
        reference_path.read_text(encoding="utf-8"),
        re.MULTILINE,
    ))
    registered = {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        for method in route.methods or ()
    }

    assert documented == registered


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
    assert config.task_audience == ENV["TASKS_OIDC_AUDIENCE"]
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
        "TASKS_OIDC_AUDIENCE",
        "AUTH_PROJECT",
        "AUDIO_BUCKET",
        "UID_HMAC_KEY",
        "DEFAULT_PRESET",
        "ROUTES_FILE",
    ],
)
def test_missing_required_config_fails(field):
    with pytest.raises(ValidationError):
        create_app(EvalConfig(**{**ENV, field: " "}))


def test_eval_config_defaults_and_overrides():
    config = EvalConfig(**ENV)
    assert (config.max_per_provider, config.internal_retries) == (2, 1)
    assert (config.router_allowed_fails, config.router_cooldown_s) == (5, 30)
    assert config.audio_bucket == ENV["AUDIO_BUCKET"]
    over = EvalConfig(**{
        **ENV, "MAX_PER_PROVIDER": "3", "INTERNAL_RETRIES": "0",
        "ROUTER_ALLOWED_FAILS": "2", "ROUTER_COOLDOWN_S": "60",
    })
    assert (over.max_per_provider, over.internal_retries) == (3, 0)
    assert (over.router_allowed_fails, over.router_cooldown_s) == (2, 60)


def test_audio_bucket_fails_closed_without_falling_back_to_datasets():
    with pytest.raises(ValidationError, match="AUDIO_BUCKET"):
        EvalConfig(**{**ENV, "AUDIO_BUCKET": ""})


@pytest.mark.parametrize("bad", ["0", "x"])
def test_eval_config_bad_numbers_fail(bad):
    with pytest.raises(ValidationError):
        EvalConfig(**{**ENV, "MAX_PER_PROVIDER": bad})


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
