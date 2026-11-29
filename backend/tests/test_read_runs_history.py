"""Run history listing: provenance, pagination and lazy prices."""

import pytest
from helpers.app import AUTH, client
from helpers.read_runs import detail, make_run

pytestmark = pytest.mark.emulator


def test_history_provenance_and_private_snapshot_paths(services):
    c = client(services=services)
    rid, _ = make_run(c)
    services.repository.update_run(
        rid,
        {
            "usage": {"input_tokens": 25, "output_tokens": 5, "calls": 2, "cost_usd": None},
            "cost_usd_est": 0.125,
            "unpriced_units": 1,
        },
    )
    saved = services.repository.get_run(rid)
    summary = c.get("/v1/runs", headers=AUTH).json()["runs"][0]
    assert summary["run_id"] == rid
    for field in ["input", "engine_versions", "engine_git_sha", "created_at", "usage",
                  "cost_usd_est", "unpriced_units", "total_units", "done_units"]:
        assert summary[field] == saved[field]
    body = detail(c, rid)
    for private in ("input_ref", "sessions", "cells_wait", "saved_config"):
        assert private not in summary and private not in body
    assert "gold/" not in str(body)


def test_history_paginates_past_default_cap_with_stable_cursor(services):
    repository = services.repository
    for i in range(7):
        repository.create_group(
            f"r{i}",
            {"created_at": f"2026-01-01T00:00:0{i}+00:00", "input": {}, "engines": []},
        )
    c = client(services=services)
    seen, cursor = [], None
    while True:
        params = {"limit": 3, **({"cursor": cursor} if cursor else {})}
        page = c.get("/v1/runs", headers=AUTH, params=params).json()
        seen += [r["run_id"] for r in page["runs"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == [f"r{i}" for i in reversed(range(7))]
    default = c.get("/v1/runs", headers=AUTH).json()
    assert len(default["runs"]) == 7 and default["next_cursor"] is None


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"cursor": "!!"}])
def test_history_rejects_bad_limit_or_cursor(services, params):
    assert client(services=services).get("/v1/runs", headers=AUTH, params=params).status_code == 422


def test_factory_prices_are_lazy_without_cloud(services):
    from helpers.app import ENV

    from onolys_eval_backend.config import EvalConfig
    from onolys_eval_backend.costs import PriceBook
    from onolys_eval_backend.services import EvalServices

    factory = EvalServices(EvalConfig(**ENV))
    assert "prices" not in factory.__dict__
    assert isinstance(factory.prices, PriceBook)
    assert "audio_bucket" not in factory.__dict__ and "repository" not in factory.__dict__
