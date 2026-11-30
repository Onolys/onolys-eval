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


def restore_fixture_ids(value, ids):
    """Restore the archived fixture's combo and interview keys in nested metric data."""
    if isinstance(value, dict):
        return {ids.get(key, key): restore_fixture_ids(item, ids) for key, item in value.items()}
    if isinstance(value, list):
        return [restore_fixture_ids(item, ids) for item in value]
    return ids.get(value, value) if isinstance(value, str) else value


def row_counts(rows, ids=None):
    counts = Counter()
    for row in rows:
        if row["metric"] == "verdict":
            extra = {key: value for key, value in row["extra"].items() if key != "text"}
            row = {**row, "extra": extra}
        counts[json.dumps(restore_fixture_ids(row, ids or {}), sort_keys=True)] += 1
    return counts


def test_report_metrics_match_original_two_combo_fixture(native_services):
    original = load_scenario("lines")
    combo_keys = {}
    for i, combo in enumerate(original["combos"]):
        key = combo_key(combo)
        scenario = {**original, "engines": ["miti"], "combos": [combo],
                    "cells": [cell for cell in original["cells"] if cell["combo"] == key]}
        run = seed(native_services, scenario, eval_run_id=f"parity-{i}")
        combo_keys[run.eval_run_id] = f"miti|{key}"

    ids = {**combo_keys, **dict(zip(run.items, run.sids, strict=True))}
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
        # The archive predates slot metrics. The current report snapshots cover those rows.
        actual = {}
        for section in body["sections"]:
            section_id = section["id"]
            if section_id == "slots":
                continue
            rows = section["rows"]
            if section_id == "leaderboard":
                rows = [row for row in rows if row["metric"] not in {"slot_accuracy", "slot_macro_f1"}]
            actual[section_id] = row_counts(rows, ids)
        assert actual == {section: row_counts(rows) for section, rows in expected.items()}, tab
