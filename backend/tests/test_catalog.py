"""Catalog wire behavior against synthetic metadata and real Firestore and shared local storage."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from helpers.app import AUTH, ENV, Verifier
from helpers.native import manifest
from helpers.runs import configure_services
from onolys_engine import Engine, RouteRegistry, load_models, load_registry, resolve_preset

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.storage import write_json

MODELS_YAML = Path(__file__).resolve().parents[2] / "config" / "models.yaml"
STAGING_ROUTES = Path(__file__).resolve().parents[2] / "config" / "staging" / "routes.yaml"




@pytest.fixture
def services(native_services, eval_routes):
    selected = configure_services(native_services)
    for path in selected.datasets.list_keys("datasets/"):
        selected.datasets.delete(path)
    return selected


def client(services=None, **env):
    return TestClient(create_app(
        EvalConfig(**{**ENV, **env}),
        verifier=Verifier({"email": "alice@example.com", "email_verified": True}),
        services=services,
    ))


def test_options_exact_ids_config_prod_and_mode_defaults(services):
    c = client(services, PROD_ENGINE="oneshot-single")
    response = c.get("/v1/options?mode=dataset", headers=AUTH)
    assert response.status_code == 200
    data = response.json()
    assert [e["id"] for e in data["engines"]] == [
        "miti", "oneshot-single", "oneshot-split", "miti-parts", "miti-jev",
    ]
    lean, oneshot, split, parts, jev = data["engines"]
    assert lean["prod"] is False and "(prod)" not in lean["label"]
    assert oneshot["engine"] == "oneshot-single" and split["engine"] == "oneshot-split"
    assert parts["engine"] == "miti-parts" and parts["prod"] is False
    assert jev["engine"] == "miti-jev" and jev["prod"] is False
    assert oneshot["prod"] is True and "(prod)" in oneshot["label"]
    assert [e["model_kind"] for e in data["engines"]] == [
        "chat", "chat", "chat", "chat", "classifier",
    ]
    assert oneshot["version"]
    assert data["defaults"] == {
        "dataset": {"engines": ["oneshot-single"], "selection": SELECTION,
                    "label": "Claude / claude-sonnet-5-5 / low (prod)"},
        "upload": {"engines": ["oneshot-single"], "selection": SELECTION,
                   "label": "Claude / claude-sonnet-5-5 / low (prod)"},
    }


SELECTION = {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["low"]}


def test_options_models_match_models_yaml(services):
    data = client(services).get("/v1/options", headers=AUTH).json()
    expected = [
        {"id": m.id, "label": m.label, "kind": m.kind, "context_tokens": m.context_tokens,
         "max_output_tokens": m.max_output_tokens,
         "tiers": [{"id": t.id, "efforts": list(t.efforts), "default_effort": t.default_effort}
                   for t in m.tiers.values()]}
        for m in load_models(MODELS_YAML).values()
    ]
    assert data["models"] == expected
    assert {m["id"]: m["kind"] for m in data["models"]} == {
        "claude": "chat", "gemini": "chat", "openai": "chat", "typesafe": "classifier",
    }


def test_default_selection_equals_resolved_mid_route_of_staging_config(services):
    registry = load_registry(STAGING_ROUTES, env={})
    mid = resolve_preset("default", registry, {})[0]["mid"]
    services.routes = registry
    data = client(services, DEFAULT_PRESET="default").get("/v1/options", headers=AUTH).json()
    tier = mid.litellm_id.split("/", 1)[1]
    effort = mid.extra_params["reasoning_effort"]
    sel = data["defaults"]["dataset"]["selection"]
    assert sel == {"models": ["claude"], "tiers": [tier], "efforts": [effort]}
    assert data["defaults"]["upload"]["selection"] == sel
    assert data["defaults"]["dataset"]["label"].endswith(f"{tier} / {effort} (prod)")


def test_default_selection_follows_a_preset_overriding_mid(services):
    services.routes = RouteRegistry(services.routes.raw_routes, {
        "configured-prod": replace(services.routes.presets["configured-prod"], routes={"mid": {
            "litellm_id": "gemini/gemini-4-neon", "extra_params": {"reasoning_effort": "high"},
        }}),
    })
    data = client(services).get("/v1/options", headers=AUTH).json()
    assert data["defaults"]["dataset"]["selection"] == {
        "models": ["gemini"], "tiers": ["gemini-4-neon"], "efforts": ["high"],
    }


def test_mid_route_outside_models_yaml_makes_options_unavailable(services):
    services.routes = RouteRegistry({"mid": {"litellm_id": "anthropic/unknown-tier"}}, {})
    response = client(services, DEFAULT_PRESET="default").get("/v1/options", headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "Engine options unavailable."}


def test_miti_production_flag_follows_config(services):
    data = client(services).get("/v1/options?mode=dataset", headers=AUTH).json()
    assert [e["id"] for e in data["engines"] if e["prod"]] == ["miti"]
    assert data["defaults"]["dataset"]["engines"] == ["miti"]


@pytest.mark.parametrize("has_gold", [False, True])
def test_upload_gold_does_not_change_engine_choices(services, has_gold):
    services.repository.create_upload("saved", {"has_gold": has_gold})
    c = client(services)
    data = c.get("/v1/options?mode=upload&upload_id=saved&has_gold=true", headers=AUTH).json()
    assert [e["id"] for e in data["engines"]] == [
        "miti", "oneshot-single", "oneshot-split", "miti-parts", "miti-jev",
    ]
    assert data["defaults"]["upload"]["engines"] == ["miti"]
    data = c.get("/v1/options?mode=upload&has_gold=true", headers=AUTH).json()
    assert "human" not in [e["id"] for e in data["engines"]]


def test_missing_upload_and_invalid_mode(services):
    c = client(services)
    assert c.get("/v1/options?mode=upload&upload_id=missing", headers=AUTH).status_code == 404
    assert c.get("/v1/options?mode=unknown", headers=AUTH).status_code == 422


def test_dataset_list_detail_and_gold_presence(services):
    source = manifest()
    write_json(services.datasets, "datasets/synthetic/manifest.json", source)
    write_json(services.datasets, "datasets/synthetic/one/gold.json", {})
    write_json(services.datasets, "datasets/ignored/nested/manifest.json", source)
    write_json(services.audio_bucket, "eval-uploads/ignored/manifest.json", source)
    c = client(services)
    response = c.get("/v1/datasets", headers=AUTH)
    assert response.status_code == 200
    expected = {k: v for k, v in source.items() if k != "sessions"}
    assert response.json() == {"datasets": [{"label_scheme": None, "language": "en", **expected, "session_count": 1}]}
    row = response.json()["datasets"][0]
    assert row["source_media"] == ["video", "transcript"] and row["transcript_origin"] == "human"
    assert row["labels_summary"] == "MITI counts" and row["miti_version"] == "4.2.1"
    detail = c.get("/v1/datasets/synthetic", headers=AUTH)
    assert detail.status_code == 200
    result = detail.json()
    assert result["source_media"] == ["video", "transcript"]
    assert result["dataset_id"] == "synthetic"
    session = result["sessions"][0]
    assert session["session_id"] == "one" and session["has_gold"] is True
    assert session["coded_span"] == source["sessions"][0]["coded_span"]
    assert session["change_goal"] == "Test goal"
    services.datasets.delete("datasets/synthetic/one/gold.json")
    assert c.get("/v1/datasets/synthetic", headers=AUTH).json()["sessions"][0]["has_gold"] is False
    assert c.get("/v1/datasets/missing", headers=AUTH).status_code == 404


@pytest.mark.parametrize("change", ["extra", "identity", "span"])
def test_invalid_manifests_fail_with_fixed_message(services, change):
    source = deepcopy(manifest())
    if change == "extra":
        source["private-secret"] = "must-never-leak"
    elif change == "identity":
        source["dataset_id"] = "different"
    else:
        source["sessions"][0]["coded_span"] = {"start_turn": 10, "end_turn": 1}
    write_json(services.datasets, "datasets/synthetic/manifest.json", source)
    c = client(services)
    for path in ["/v1/datasets", "/v1/datasets/synthetic"]:
        response = c.get(path, headers=AUTH)
        assert response.status_code == 503
        assert response.json() == {"detail": "Dataset catalog unavailable."}


def test_default_composition_is_lazy_but_usable_without_cloud(tmp_path, monkeypatch):
    from google.cloud import firestore, storage

    def forbidden(*args, **kwargs):
        raise AssertionError("ADC must remain lazy")

    monkeypatch.setattr(storage, "Client", forbidden)
    monkeypatch.setattr(firestore, "Client", forbidden)
    routes = tmp_path / "routes.yaml"
    routes.write_text(
        "oneshot:\n  litellm_id: synthetic/model\n"
        "mid:\n  litellm_id: anthropic/claude-sonnet-5-5\n  extra_params: {reasoning_effort: low}\n"
        "presets:\n  configured-prod: {}\n"
    )
    monkeypatch.setenv("MODELS_FILE", str(MODELS_YAML))
    c = client(ROUTES_FILE=str(routes))
    assert c.app.state.services is not None
    assert c.get("/v1/datasets").status_code == 401
    response = c.get("/v1/options?mode=dataset", headers=AUTH)
    assert response.status_code == 200
    options = response.json()
    assert {"miti-parts", "miti-jev"} <= {engine["id"] for engine in options["engines"]}
    jev = next(model for model in options["models"] if model["id"] == "typesafe")
    assert jev["tiers"] == [{"id": "jev-1.14.0", "efforts": ["none"], "default_effort": "none"}]
    registry = c.app.state.services.routes
    assert c.app.state.services.routes is registry
    assert Engine.load("oneshot-single").output_schema()


def test_bucket_failures_never_expose_details(services):
    def fail(prefix):
        raise RuntimeError("private paths and credentials")

    services.datasets.list_keys = fail
    response = client(services).get("/v1/datasets", headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "Dataset catalog unavailable."}


def test_all_shipped_engine_options_use_public_protocol_metadata(services):
    data = client(services).get("/v1/options", headers=AUTH).json()
    ai = [entry for entry in data["engines"] if entry["engine"] != "human"]
    assert [entry["id"] for entry in ai] == [
        "miti", "oneshot-single", "oneshot-split", "miti-parts", "miti-jev",
    ]
    for entry in ai:
        assert entry["version"] == Engine.load(entry["id"]).protocol().version
        assert entry["engine"] == entry["id"]


def test_native_repository_and_blob_composition_use_explicit_project(services):
    assert services.repository.client.project == services.config.project == "demo-test"
    assert services.repository.db.blobs is services.blobs
    assert services.audio_bucket is services.blobs
    assert services.repository is services.repository
    assert services.audio_bucket is services.audio_bucket


def test_options_storage_failure_and_unavailable_production_choices_are_safe(services):
    def fail(upload_id):
        raise RuntimeError("private diagnostic")

    services.repository.get_upload = fail
    response = client(services).get("/v1/options?mode=upload&upload_id=saved", headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "Upload unavailable."}
    for env in [{"PROD_ENGINE": "missing"}, {"DEFAULT_PRESET": "test-failure"}]:
        response = client(services, **env).get("/v1/options", headers=AUTH)
        assert response.status_code == 503
        assert response.json() == {"detail": "Engine options unavailable."}


def test_catalog_lists_wider_label_schemes(services):
    for dataset_id, version, scheme in (
        ("miti-four", "4.0", "MITI 4.0 (questions/reflections only)"),
        ("not-miti", None, "MISC 2.5 mapped to MITI"),
    ):
        data = {**manifest(), "dataset_id": dataset_id, "miti_version": version,
                "label_scheme": scheme}
        write_json(services.datasets, f"datasets/{dataset_id}/manifest.json", data)
    rows = {r["dataset_id"]: r for r in client(services).get("/v1/datasets", headers=AUTH).json()["datasets"]}
    assert rows["miti-four"]["miti_version"] == "4.0"
    assert rows["not-miti"]["miti_version"] is None
    assert rows["not-miti"]["label_scheme"] == "MISC 2.5 mapped to MITI"


def test_catalog_lists_committed_public_datasets(services):
    from pathlib import Path

    from onolys_eval.manifest import load_manifest
    root = Path(__file__).resolve().parents[2] / "datasets"
    for ident in ("casaa-miti-practice", "mi-tags-sample", "annomi", "hlqc", "automisc-human", "welivita-mi", "phac-en"):
        manifest = load_manifest(root / ident / "manifest.yaml")
        data = manifest.model_dump(mode="json")
        if manifest.sessions_from_source:
            # The committed YAML omits sessions; the bucket manifest.json lists all of them.
            data["sessions"] = [{
                "session_id": f"counsel-chat-{n}", "title": f"CounselChat thread {n}",
                "clinician_labels": ["helper"], "code_header": None, "change_goal": "x",
                "change_goal_source": "curated", "coded_span": None, "notes": ""}
                for n in range(2000)]
        write_json(services.datasets, f"datasets/{ident}/manifest.json", data)
    c = client(services)
    rows = {r["dataset_id"]: r for r in c.get("/v1/datasets", headers=AUTH).json()["datasets"]}
    assert rows["casaa-miti-practice"]["session_count"] == 12
    assert rows["casaa-miti-practice"]["miti_version"] == "4.0"
    assert rows["mi-tags-sample"]["session_count"] == 2 and rows["mi-tags-sample"]["miti_version"] == "4.2"
    assert "Structure Statement" in rows["mi-tags-sample"]["label_scheme"]
    detail = c.get("/v1/datasets/mi-tags-sample", headers=AUTH)
    assert detail.status_code == 200 and detail.json()["sessions"][0]["session_id"] == "type-1-diabetes-counseling"
    assert rows["annomi"]["session_count"] == 133 and rows["annomi"]["miti_version"] is None
    assert rows["annomi"]["source_media"] == ["video", "transcript"]
    assert rows["annomi"]["label_scheme"] == "AnnoMI codes mapped to MITI counts (partial)"
    assert rows["hlqc"]["session_count"] == 258 and rows["hlqc"]["transcript_origin"] == "auto_captions"
    assert rows["hlqc"]["label_scheme"] == "Session quality label (high/low) only"
    assert rows["automisc-human"]["session_count"] == 20 and rows["automisc-human"]["miti_version"] is None
    assert rows["automisc-human"]["label_scheme"] == "MISC 2.5 (human) mapped to MITI counts"
    assert rows["welivita-mi"]["session_count"] == 2000 and rows["welivita-mi"]["transcript_origin"] == "human"
    assert rows["welivita-mi"]["source_media"] == ["transcript"] and "CC BY-NC-SA" in rows["welivita-mi"]["license_note"]
    assert rows["phac-en"]["session_count"] == 4 and rows["phac-en"]["miti_version"] is None
    assert rows["phac-en"]["label_scheme"] == "none" and rows["phac-en"]["source_media"] == ["video", "transcript"]
    assert rows["phac-en"]["labels_summary"] == "No human labels (transcript only)"
    assert rows["phac-en"]["language"] == "en" and "Government of Canada" in rows["phac-en"]["license_note"]
