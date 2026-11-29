"""Service wiring: STT parameters, injection and lazy client creation."""

import pytest
from helpers.app import AUTH, client
from helpers.uploads import Stt, local_queue
from onolys_engine import load_registry

from onolys_eval_backend.config import EvalConfig


def test_production_stt_params_match_configured_preset_and_language(tmp_path):
    from helpers.app import ENV

    from onolys_eval_backend.services import EvalServices

    (tmp_path / "stt_providers.yaml").write_text("""default: fallback
providers:
  fallback: {provider: fixture, model: fallback}
  configured: {provider: google, model: configured-chirp, options: {location: eu}}
""")
    services = EvalServices(
        EvalConfig(**{**ENV, "ROUTES_FILE": str(tmp_path / "routes.yaml")})
    )
    (tmp_path / "routes.yaml").write_text(
        "mid: {litellm_id: openai/fixture}\npresets:\n  configured-prod:\n    routes: {}\n    stt: configured\n"
    )
    services.routes = load_registry(tmp_path / "routes.yaml", env={})
    params = services.stt_params("fr")
    assert params.provider == "google" and params.model == "configured-chirp"
    assert params.language == "fr" and params.diarization is True
    assert params.options == {"location": "eu"}


def test_services_allow_explicit_queue_and_stt_factory_injection():
    from helpers.app import ENV

    from onolys_eval_backend.services import EvalServices

    queue, factory = local_queue(), lambda provider: Stt()
    services = EvalServices(EvalConfig(**ENV), queue=queue, stt_factory=factory)
    assert services.queue is queue and services.stt_factory is factory


def test_app_startup_does_not_create_queue_or_stt_clients(monkeypatch):
    from google.cloud import tasks_v2
    from onolys_api.transcription.google_chirp import GoogleChirp3

    def forbidden(*args, **kwargs):
        raise AssertionError("startup attempted provider I/O")

    monkeypatch.setattr(tasks_v2, "CloudTasksClient", forbidden)
    monkeypatch.setattr(GoogleChirp3, "__init__", forbidden)
    with client() as c:
        assert c.get("/v1/me", headers=AUTH).status_code == 200


@pytest.mark.parametrize(
    ("provider", "language", "expected"),
    [
        ("google", "en", "en-US"),
        ("google_chirp", "en", "en-US"),
        ("google", "en-US", "en-US"),
        ("google", "en-GB", "en-GB"),
        ("google", "fr", "fr"),
        ("fixture", "en", "en"),
    ],
)
def test_default_english_maps_to_supported_google_stt_locale_only(
    tmp_path, provider, language, expected
):
    from helpers.app import ENV

    from onolys_eval_backend.services import EvalServices

    (tmp_path / "stt_providers.yaml").write_text(
        f"default: selected\nproviders:\n  selected: {{provider: {provider}, model: chirp_3}}\n"
    )
    services = EvalServices(
        EvalConfig(**{**ENV, "ROUTES_FILE": str(tmp_path / "routes.yaml")})
    )
    (tmp_path / "routes.yaml").write_text(
        "mid: {litellm_id: openai/fixture}\npresets:\n  configured-prod:\n    routes: {}\n    stt: selected\n"
    )
    services.routes = load_registry(tmp_path / "routes.yaml", env={})
    assert services.stt_params(language).language == expected
