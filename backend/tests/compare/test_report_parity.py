"""The same saved cells yield the same report metrics across two independent launches."""
import json
from collections import Counter
from pathlib import Path

from compare.data import load_scenario
from helpers.app import AUTH, client
from helpers.compare_seed import seed

from onolys_eval_backend.matrix import combo_key

# Metric rows from the three original 'lines' web report fixtures at 520c9fd.
BASE_ROWS = Path(__file__).with_name("fixtures") / "lines-base-report-rows.json"


def rename_run_ids(value, combo_keys):
    """Restore fixture combo keys in metric rows, including nested metric results."""
    if isinstance(value, dict):
        return {combo_keys.get(key, key): rename_run_ids(item, combo_keys)
                for key, item in value.items()}
    if isinstance(value, list):
        return [rename_run_ids(item, combo_keys) for item in value]
    if isinstance(value, str):
        for run_id, key in combo_keys.items():
            value = value.replace(run_id, key)
        return value
    return value


def row_counts(rows):
    return Counter(json.dumps(row, sort_keys=True) for row in rows)


def test_report_metrics_match_original_two_combo_fixture(native_services):
    original = load_scenario("lines")
    combo_keys = {}
    for i, combo in enumerate(original["combos"]):
        key = combo_key(combo)
        scenario = {**original, "engines": ["miti"], "combos": [combo],
                    "cells": [cell for cell in original["cells"] if cell["combo"] == key]}
        run = seed(native_services, scenario, eval_run_id=f"parity-{i}")
        combo_keys[run.eval_run_id] = f"miti|{key}"

    saved = [native_services.repository.get_run(rid) for rid in combo_keys]
    assert len(saved) == len({run["launch_id"] for run in saved}) == 2
    assert len({run["session_set_hash"] for run in saved}) == 1

    http = client(services=native_services)
    for tab, expected in json.loads(BASE_ROWS.read_text()).items():
        response = http.get(f"/v1/compare/reports/{tab}",
                            params={"runs": ",".join(combo_keys)}, headers=AUTH)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["meta"]["pairing"] == {"paired": 2, "of": 2}
        assert {entry["combo_key"] for entry in body["meta"]["combos"]} == set(combo_keys)
        actual = {section["id"]: row_counts(rename_run_ids(section["rows"], combo_keys))
                  for section in body["sections"]}
        assert actual == {section: row_counts(rows) for section, rows in expected.items()}, tab
