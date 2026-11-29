"""Report YAML: load checks, evaluation, and the shipped reports against snapshots.

Refresh deliberately with `--snapshot-update`.
"""
import json
from shutil import copytree

import pytest
from compare.data import SCENARIOS
from helpers.reference import load_original_tabs
from helpers.report_tab_values import (
    align_with_original,
    original_keys,
    report_values,
    to_original_names,
)
from helpers.snapshots import CompactJSONSnapshotExtension
from test_app import AUTH, client
from test_compare_goldens import round_floats

from onolys_eval_backend.reports import REPORTS_DIR, load_reports


@pytest.fixture
def served(compare_world):
    def make(name):
        seeded = compare_world.shared(name)
        c = client(services=seeded.services)
        base = f'/v1/eval-runs/{seeded.eval_run_id}/reports'
        return lambda path="", **kw: c.get(base + path, headers=AUTH, **kw), c, base, seeded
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

    get, _, _, seeded = served("counts_golden")
    assert {r["id"] for r in get().json()["reports"]} == set(reports)
    response = get("/mine")
    assert response.status_code == 200
    out = response.json()
    assert out["title"] == "Mine"
    [section] = out["sections"]
    assert {r["metric"] for r in section["rows"]} == {"count_error", "ops_cost"}
    assert {r["combo"] for r in section["rows"]} == set(seeded.keys)


# ---- endpoints ------------------------------------------------------------------------------

def test_list_and_get_report(served):
    get, c, base, _ = served("lines")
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
    get, _, _, _ = served("lines")
    assert get("/nope").status_code == 404
    assert get("/overview", params={"combos": "unknown"}).status_code == 422


def test_combos_param_limits_rows(served):
    get, _, _, _ = served("lines")
    full = get("/overview").json()
    one = full["sections"][0]["rows"][0]["combo"]
    only = get("/overview", params={"combos": one}).json()
    assert {r["combo"] for s in only["sections"] for r in s["rows"]} == {one}


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("report", ["overview", "deep-dive", "analysis"])
def test_report_matches_snapshot(served, snapshot, name, report):
    """Every shipped report on every saved scenario: status and body (numbers must not move).

    One snapshot file holds the status and everything outside the sections; each section has its
    own file, so no tracked file grows past the repository size cap."""
    get, _, _, _ = served(name)
    response = get("/" + report)
    snap = snapshot.use_extension(CompactJSONSnapshotExtension)
    body = response.json()
    sections = body.pop("sections", None)
    top = {"status": response.status_code, "body": body}
    if sections is not None:
        top["section_ids"] = [section["id"] for section in sections]
    assert top == snap(matcher=round_floats, name="report")
    for section in sections or []:
        assert section == snap(matcher=round_floats, name=section["id"])


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("report", ["overview", "deep-dive", "analysis"])
def test_report_values_match_original_tabs(served, name, report):
    """Compare live reports with immutable pre-report tab numbers, not new-shape snapshots.

    The compare is limited to the combos the original tabs measured; the grid's other engine
    cells have no original. Only the new names are mapped back (see `to_original_names`)."""
    original = load_original_tabs()[f'{report}-{name}']
    get, _, _, seeded = served(name)
    params = {'combos': ','.join(original_keys(original))} if original['status'] == 200 else {}
    response = get('/' + report, params=params)
    actual = report_values({'status': response.status_code, 'body': response.json()}, report)
    # Match the precision of the original syrupy snapshots, including nested figures.
    actual = json.loads(json.dumps(actual), parse_float=lambda value: round(float(value), 9))
    group = seeded.services.repository.get_run(seeded.eval_run_id)
    progress = {'done_units': group['done_units'], 'total_units': group['total_units']}
    to_original_names(actual, original, report, seeded.labels, progress)
    align_with_original(actual, original)
    assert actual == original
