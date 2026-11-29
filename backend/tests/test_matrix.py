"""Table tests for selection validation, plan_units and the request/run wiring."""
# ruff: noqa: F811, F401

import json
from pathlib import Path

import pytest
from test_app import AUTH, client
from test_runs import eval_routes, queued, services, start

from onolys_eval_backend.matrix import RunTooLarge, SelectionError, plan_units, validate_selection

FIXTURE = json.loads(
    (Path(__file__).parents[2] / "fixtures" / "selection_cases.json").read_text()
)
KEYS = lambda items: [f"{c['model']}/{c['tier']}/{c['effort']}" for c in items]  # noqa: E731


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_table(case):
    expect = case["expect"]
    needs = any(e != "human" for e in case["engines"])
    sessions = [{"session_id": f"s{i}"} for i in range(case["sessions"])]

    def run():
        combos, dropped = validate_selection(FIXTURE["models"], case["selection"], needs)
        return combos, dropped, plan_units(sessions, case["engines"], combos, case["repeats"])

    if "error" in expect:
        with pytest.raises((SelectionError, RunTooLarge)) as err:
            run()
        assert str(err.value) == expect["error"]
        return
    combos, dropped, units = run()
    assert KEYS(combos) == expect["combos"] and KEYS(dropped) == expect["dropped"]
    assert len(units) == expect["units"]


def test_plan_units_shape():
    combo = {"model": "claude", "tier": "t", "effort": "low"}
    units = plan_units(
        [{"session_id": "a"}], ["miti", "human"], [combo], 3
    )
    assert units[-1] == {
        "session_id": "a", "engine": "human", "combo": None, "combo_key": None,
        "repeat": 0,
    }
    assert [u["repeat"] for u in units[:3]] == [0, 1, 2]
    assert units[0]["combo_key"] == "claude/t/low" and units[0]["combo"] == combo


SEL = {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["low", "high"]}


def test_legacy_presets_body_422(services):
    c = client(services=services)
    response = c.post(
        "/v1/runs", headers=AUTH,
        json={"input": {"dataset_id": "synthetic", "session_ids": ["one"]},
              "engines": ["miti"], "presets": ["configured-prod"], "repeats": 1},
    )
    assert response.status_code == 422
    assert services.repository.list_runs() == {}


def test_dataset_without_human_gets_human_counted_and_echo(services):
    c = client(services=services)
    response = start(c, engines=["miti"], selection=SEL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["engines"] == ["miti", "human"]
    doc = services.repository.get_run(body["run_id"])
    # 1 session x (human + 2 combos); human is complete at creation, no units are stored.
    assert (doc["total_units"], doc["completed_units"], doc["done_units"]) == (3, 1, 1)
    assert {c["model"] + "/" + c["tier"] + "/" + c["effort"] for c in doc["combos"]} == {
        "claude/claude-sonnet-5-5/low", "claude/claude-sonnet-5-5/high"}


def test_specific_422_message_and_no_writes(services):
    c = client(services=services)
    bad = {"models": ["claude"], "tiers": [], "efforts": ["low"]}
    response = start(c, engines=["miti"], selection=bad)
    assert response.status_code == 422
    assert response.json()["detail"] == "Model 'claude' has no selected tier."
    assert services.repository.list_runs() == {} and queued(services) == []


def test_run_too_large_message(services):
    c = client(services=services)
    ids = [f"s-{i}" for i in range(500)]
    response = start(
        c, input={"dataset_id": "synthetic", "session_ids": ids},
        engines=["human"], selection={"models": [], "tiers": [], "efforts": []},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Run has 500 units; the maximum is 499. Remove sessions, combos or repeats.")


def test_rerun_dataset_adds_human_and_rejects_legacy(services):
    c = client(services=services)
    rid = start(c, engines=["miti"], selection=SEL).json()["run_id"]
    ok = c.post(f"/v1/runs/{rid}/rerun", headers=AUTH,
                json={"engines": ["miti"], "selection": SEL, "repeats": 1})
    assert ok.status_code == 200, ok.text
    assert ok.json()["engines"] == ["miti", "human"]
    legacy = c.post(f"/v1/runs/{rid}/rerun", headers=AUTH,
                    json={"engines": ["miti"], "presets": ["other"], "repeats": 1})
    assert legacy.status_code == 422


def test_openai_full_matrix_pins_routes_and_drops_only_sol_none(services):
    selection = {
        "models": ["openai"], "tiers": ["gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna"],
        "efforts": ["none", "low", "medium", "high", "xhigh", "max"],
    }
    response = start(client(services=services), selection=selection)
    assert response.status_code == 200, response.text
    doc = services.repository.get_run(response.json()["run_id"])
    assert len(doc["combos"]) == 17
    assert all(combo["model"] == "openai" for combo in doc["combos"])
    assert not any(c["tier"] == "gpt-6.1-sol" and c["effort"] == "none" for c in doc["combos"])
    resolved = doc["saved_config"]["resolved_combos"]
    assert len(resolved) == 17
    for key, item in resolved.items():
        route = item["route"]
        assert route["litellm_id"].startswith("openai/gpt-6")
        assert route["context_tokens"] == 1050000
        assert route["extra_params"]["reasoning_effort"] == key.rsplit("/", 1)[1]
