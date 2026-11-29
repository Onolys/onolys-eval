"""Immutable selection snapshots retain the engine's full execution route."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from onolys_engine import InputError, load_models, load_registry

from onolys_eval_backend.scheduler.routes import route_snapshot


def services():
    root = Path(__file__).resolve().parents[3]
    return SimpleNamespace(
        models=load_models(root / "config/models.yaml"),
        routes=load_registry(root / "config/staging/routes.yaml", env={}),
    )


def test_snapshot_uses_public_model_caps_and_keeps_every_route_field():
    state = services()
    model = next(iter(state.models.values()))
    tier = next(iter(model.tiers.values()))
    snapshot = route_snapshot(state, "default", {
        "model": model.id, "tier": tier.id, "effort": tier.default_effort,
    })
    assert snapshot.version == 1
    route = snapshot.route
    assert route.litellm_id == f"{model.provider}/{tier.id}"
    assert route.max_output_tokens == model.max_output_tokens
    assert route.context_tokens == model.context_tokens
    assert route.supports_temperature == model.supports_temperature
    assert route.extra_params["reasoning_effort"] == tier.default_effort
    assert set(snapshot.model_dump()["route"]) >= {
        "max_retries", "timeout_s", "backoff_s", "max_concurrency", "structured_output_mode",
    }


def test_snapshot_rejects_an_unknown_model_before_execution():
    with pytest.raises(InputError):
        route_snapshot(services(), "default", {"model": "missing", "tier": "bad", "effort": "low"})
