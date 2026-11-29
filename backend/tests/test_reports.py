"""Report YAML: load checks, evaluation, and the shipped reports against snapshots.

Refresh deliberately with `--snapshot-update`.
"""
import json
from shutil import copytree
from types import SimpleNamespace

import pytest
from helpers.reference import load_original_tabs
from helpers.report_tab_values import align_with_original, report_values
from helpers.snapshots import CompactJSONSnapshotExtension
from test_app import AUTH, client
from test_compare_goldens import SCENARIOS, round_floats
from test_compare_load import FIXTURES, fakes

from onolys_eval_backend import compare_routes
from onolys_eval_backend.costs import PriceBook
from onolys_eval_backend.reports import REPORTS_DIR, load_reports


@pytest.fixture
def served(monkeypatch):
    def make(name):
        scenario = json.loads((FIXTURES / f"{name}.json").read_text())
        source = fakes.FakeEvalRunSource(scenario)
        monkeypatch.setattr(compare_routes, "ServiceEvalRunSource", lambda services: source)
        c = client(services=SimpleNamespace(prices=PriceBook(scenario["prices"])))
        base = f'/v1/eval-runs/{scenario["eval_run"]["eval_run_id"]}/reports'
        return lambda path="", **kw: c.get(base + path, headers=AUTH, **kw), c, base
    return make


# ---- loader ---------------------------------------------------------------------------------

def write(tmp_path, name, text):
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / f"{name}.yaml").write_text(text)
    return tmp_path


MINIMAL = """
report: {id}
title: Mine
sections:
  - id: a
    title: A
    metrics: [{metrics}]
    chart: {{use: table.ranked}}
"""


def test_shipped_reports_load():
    reports = load_reports()
    assert set(reports) == {path.stem for path in REPORTS_DIR.glob("*.yaml")}
    assert {"analysis", "deep-dive", "overview"} <= reports.keys()
    assert REPORTS_DIR.is_dir()


def test_unknown_metric_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(id="mine", metrics="no_such_metric"))
    with pytest.raises(ValueError, match="unknown metric 'no_such_metric'"):
        load_reports(tmp_path)


def test_duplicate_section_ids_are_a_load_error(tmp_path):
    text = MINIMAL.format(id="mine", metrics="count_error") + """
  - id: a
    title: Again
    metrics: [count_error]
    chart: {use: table.ranked}
"""
    write(tmp_path, "mine", text)
    with pytest.raises(ValueError, match="duplicate section ids"):
        load_reports(tmp_path)


def test_report_id_must_match_file_name(tmp_path):
    write(tmp_path, "one", MINIMAL.format(id="two", metrics="count_error"))
    with pytest.raises(ValueError, match="must match the file name"):
        load_reports(tmp_path)


def test_unknown_key_is_a_load_error(tmp_path):
    write(tmp_path, "mine", MINIMAL.format(id="mine", metrics="count_error") + "extra: 1\n")
    with pytest.raises(ValueError):
        load_reports(tmp_path)


def test_new_report_is_one_yaml_with_no_code(tmp_path, served, monkeypatch):
    from onolys_eval_backend import app

    directory = copytree(REPORTS_DIR, tmp_path / "reports")
    write(directory, "mine", MINIMAL.format(id="mine", metrics="count_error, ops_cost"))
    reports = load_reports(directory)
    assert set(reports) == {*load_reports(), "mine"}
    monkeypatch.setattr(app, "load_reports", lambda: load_reports(directory))

    get, _, _ = served("counts_golden")
    assert {r["id"] for r in get().json()["reports"]} == set(reports)
    response = get("/mine")
    assert response.status_code == 200
    out = response.json()
    assert out["title"] == "Mine"
    [section] = out["sections"]
    assert {r["metric"] for r in section["rows"]} == {"count_error", "ops_cost"}
    scenario = json.loads((FIXTURES / "counts_golden.json").read_text())
    assert {r["combo"] for r in section["rows"]} == {c["combo_key"] for c in scenario["eval_run"]["combos"]}


# ---- endpoints ------------------------------------------------------------------------------

def test_list_and_get_report(served):
    get, c, base = served("lines")
    assert c.get(base).status_code == 401
    listed = get().json()["reports"]
    assert [r["id"] for r in listed] == sorted(load_reports())
    assert {"analysis", "deep-dive", "overview"} <= {r["id"] for r in listed}
    body = get("/overview").json()
    assert body["title"] == "Overview"
    section = body["sections"][0]
    assert set(section) == {"id", "title", "caption", "chart", "collapsed", "rows", "cohort", "notes"}
    assert section["chart"] == {"use": "table.ranked", "with": {"sort": "count_error", "order": "asc"}}


def test_unknown_report_and_bad_combos(served):
    get, _, _ = served("lines")
    assert get("/nope").status_code == 404
    assert get("/overview", params={"combos": "unknown"}).status_code == 422


def test_combos_param_limits_rows(served):
    get, _, _ = served("lines")
    full = get("/overview").json()
    one = full["sections"][0]["rows"][0]["combo"]
    only = get("/overview", params={"combos": one}).json()
    assert {r["combo"] for s in only["sections"] for r in s["rows"]} == {one}


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("report", ["overview", "deep-dive", "analysis"])
def test_report_matches_snapshot(served, snapshot, name, report):
    """Every shipped report on every saved scenario: status and body (numbers must not move)."""
    get, _, _ = served(name)
    response = get("/" + report)
    snap = snapshot.use_extension(CompactJSONSnapshotExtension)
    assert {"status": response.status_code, "body": response.json()} == snap(matcher=round_floats)


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("report", ["overview", "deep-dive", "analysis"])
def test_report_values_match_original_tabs(served, name, report):
    """Compare live reports with immutable pre-report tab numbers, not new-shape snapshots."""
    reference = load_original_tabs()
    get, _, _ = served(name)
    response = get('/' + report)
    actual = report_values({'status': response.status_code, 'body': response.json()}, report)
    # Match the precision of the original syrupy snapshots, including nested figures.
    actual = json.loads(json.dumps(actual), parse_float=lambda value: round(float(value), 9))
    original = reference[f'{report}-{name}']
    align_with_original(actual, original)
    assert actual == original
