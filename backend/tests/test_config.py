"""Explicit native settings validate deployments without product service requirements."""

import pytest
from onolys_engine import ConfigError
from pydantic_settings import BaseSettings

from onolys_eval_backend.config import EvalConfig

VALUES = {
    "ENV": "staging", "GCP_PROJECT": "onolys-test", "REGION": "europe-west1",
    "AUTH_PROJECT": "onolys-test", "AUDIO_BUCKET": "audio-eval",
    "TASKS_QUEUE": "projects/p/locations/europe-west1/queues/eval-runs",
    "TASKS_SA": "tasks@onolys-test.iam.gserviceaccount.com",
    "WORKER_URL": "https://worker.example", "UID_HMAC_KEY": "test-hmac-key",
    "BLOB_SIGNER_EMAIL": "api@onolys-test.iam.gserviceaccount.com",
    "CORS_ORIGINS": "https://eval.example", "SERVICE_URL": "https://backend.example",
    "DATASETS_BUCKET": "datasets", "EVAL_ALLOWED_EMAILS": "a@example.com",
    "ROUTES_FILE": "config/staging/routes.yaml", "DEFAULT_PRESET": "configured-prod",
}


def test_native_settings_use_worker_audience_without_product_credentials():
    config = EvalConfig.from_env(VALUES)
    assert isinstance(config, BaseSettings)
    assert config.task_audience == VALUES["WORKER_URL"]
    assert config.auth_project == VALUES["AUTH_PROJECT"]
    assert config.environment == "staging" and config.project == "onolys-test"
    assert config.default_preset == "configured-prod"


@pytest.mark.parametrize("name", [
    "ENV", "REGION", "AUDIO_BUCKET", "WORKER_URL", "SERVICE_URL", "TASKS_QUEUE",
    "TASKS_SA", "DATASETS_BUCKET", "ROUTES_FILE", "DEFAULT_PRESET", "UID_HMAC_KEY",
])
def test_missing_cloud_setting_fails_closed(name):
    env = {key: value for key, value in VALUES.items() if key != name}
    with pytest.raises(ConfigError, match=name):
        EvalConfig.from_env(env)


def test_explicit_environment_does_not_take_ambient_values(monkeypatch):
    monkeypatch.setenv("EVAL_MAX_PER_PROVIDER", "99")
    monkeypatch.setenv("WORKER_URL", "https://ambient.example")
    config = EvalConfig.from_env(VALUES)
    assert config.max_per_provider == 2 and config.worker_url == VALUES["WORKER_URL"]
    with pytest.raises(ConfigError, match="WORKER_URL"):
        EvalConfig.from_env({key: value for key, value in VALUES.items() if key != "WORKER_URL"})


def test_normalizes_allowlist_and_endpoint_slashes():
    config = EvalConfig.from_env({
        **VALUES, "EVAL_ALLOWED_EMAILS": " Alice@Example.com, ,alice@example.com, Bob@Example.com ",
        "EVAL_MAX_PER_PROVIDER": " ", "WORKER_URL": " https://worker.example/// ",
    })
    assert config.allowed_emails == frozenset({"alice@example.com", "bob@example.com"})
    assert config.max_per_provider == 2
    assert config.worker_url == config.task_audience == "https://worker.example"


@pytest.mark.parametrize("name, field, minimum", [
    ("EVAL_MAX_PER_PROVIDER", "max_per_provider", 1),
    ("EVAL_INTERNAL_RETRIES", "internal_retries", 0),
    ("EVAL_ROUTER_ALLOWED_FAILS", "router_allowed_fails", 0),
    ("EVAL_ROUTER_COOLDOWN_S", "router_cooldown_s", 0),
])
def test_settings_validate_numeric_bounds(name, field, minimum):
    assert getattr(EvalConfig.from_env({**VALUES, name: str(minimum)}), field) == minimum
    for bad in (str(minimum - 1), "invalid"):
        with pytest.raises(ConfigError, match=name):
            EvalConfig.from_env({**VALUES, name: bad})


def test_local_blob_directory_uses_supported_shared_factory(tmp_path):
    from onolys_api.data.local_blobs import LocalBlobStore

    from onolys_eval_backend.services import EvalServices

    config = EvalConfig.from_env({
        **VALUES, "ENV": "local", "AUDIO_BUCKET": "", "FAKE_BLOB_DIR": str(tmp_path),
    })
    services = EvalServices(config)
    assert isinstance(services.blobs, LocalBlobStore)
    assert services.blobs.root == tmp_path
    assert services.stt_factory("fixture") is services.stt_factory("fixture")


def test_audit_secret_is_available_without_printing_its_value():
    config = EvalConfig.from_env(VALUES)
    assert config.uid_hmac_key.get_secret_value() == VALUES["UID_HMAC_KEY"]
    assert VALUES["UID_HMAC_KEY"] not in repr(config)
