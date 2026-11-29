"""Explicit native settings validate deployments without product service requirements."""

import pytest
from pydantic import ValidationError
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
    config = EvalConfig(**VALUES)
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
    with pytest.raises(ValidationError, match=name):
        EvalConfig(**env)


def test_reads_the_environment_and_keyword_arguments_win(monkeypatch):
    for name, value in VALUES.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("EVAL_MAX_PER_PROVIDER", "3")
    monkeypatch.setenv("TASKS_OIDC_AUDIENCE", "")  # empty counts as unset
    config = EvalConfig()
    assert config.max_per_provider == 3 and config.task_audience == VALUES["WORKER_URL"]
    assert config.cors_origins == ("https://eval.example",)
    assert EvalConfig(EVAL_MAX_PER_PROVIDER="4").max_per_provider == 4
    monkeypatch.delenv("WORKER_URL")
    with pytest.raises(ValidationError, match="WORKER_URL"):
        EvalConfig()


def test_project_names_fall_back_to_each_other():
    without = {k: v for k, v in VALUES.items() if k not in {"GCP_PROJECT", "AUTH_PROJECT"}}
    assert EvalConfig(**without, GCP_PROJECT="data").auth_project == "data"
    config = EvalConfig(**without, AUTH_PROJECT="idp")
    assert config.project == "idp" and config.auth_project == "idp"
    config = EvalConfig(**without, GCP_PROJECT="data", AUTH_PROJECT=" ")
    assert config.project == config.auth_project == "data"


def test_normalizes_allowlist_and_endpoint_slashes():
    config = EvalConfig(**{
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
    assert getattr(EvalConfig(**{**VALUES, name: str(minimum)}), field) == minimum
    for bad in (str(minimum - 1), "invalid"):
        with pytest.raises(ValidationError, match=name):
            EvalConfig(**{**VALUES, name: bad})


def test_local_blob_directory_uses_supported_shared_factory(tmp_path):
    from onolys_api.data.local_blobs import LocalBlobStore

    from onolys_eval_backend.services import EvalServices

    config = EvalConfig(**{
        **VALUES, "ENV": "local", "AUDIO_BUCKET": "", "FAKE_BLOB_DIR": str(tmp_path),
    })
    services = EvalServices(config)
    assert isinstance(services.blobs, LocalBlobStore)
    assert services.blobs.root == tmp_path
    assert services.stt_factory("fixture") is services.stt_factory("fixture")


def test_audit_secret_is_available_without_printing_its_value():
    config = EvalConfig(**VALUES)
    assert config.uid_hmac_key.get_secret_value() == VALUES["UID_HMAC_KEY"]
    assert VALUES["UID_HMAC_KEY"] not in repr(config)
