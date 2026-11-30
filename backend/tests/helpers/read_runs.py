"""Run builders and read helpers shared by the run read-path tests."""

import hashlib
from copy import deepcopy
from datetime import UTC, datetime, timedelta

from helpers.app import AUTH
from helpers.runs import start
from helpers.uploads import gold
from onolys_api.data.blobs import pack
from onolys_eval.metrics.comparison import Scores
from onolys_eval.metrics.formulas import compute_summaries

from onolys_eval_backend.eval_cells import EvalCell, RouteSnapshot
from onolys_eval_backend.storage import read_json, write_json

LOW = "claude/claude-sonnet-5-5/low"
MED, HIGH = "claude/claude-sonnet-5-5/medium", "claude/claude-sonnet-5-5/high"


def scores(**counts):
    data = gold()
    return Scores(
        counts={**data["counts"], **counts}, globals=data["globals"], summaries={"pct_cr": -999}
    ).model_dump(mode="json")


def gold_with(session_id="one", **counts):
    data = {**gold(), "session_id": session_id}
    data["counts"] = {**data["counts"], **counts}
    data["summaries"] = compute_summaries(data["counts"], data["globals"])
    return data


def lean_report(sc):
    """A prod lean report whose projection is exactly the given Scores dump."""
    return {
        "behaviours": [{"item_id": k, "onolys_count": {"mean": v}} for k, v in sc["counts"].items()],
        "globals": [{"item_id": k, "onolys": {"score": v}} for k, v in sc["globals"].items()],
    }


def make_run(c, **overrides):
    """Create through the real endpoint; returns (eval run id, {dataset id: prod sid})."""
    response = start(c, **overrides)
    assert response.status_code == 200, response.text
    (row,) = response.json()["runs"]
    rid = row["run_id"]
    doc = c.app.state.services.repository.get_run(rid)
    return rid, {e["dataset_session_id"]: sid for sid, e in doc["sessions"].items()}


def put_run(
    services, rid, sid, combo_key, repeat=0, attempt=0, *, status="done", report=None,
    error=None, usage=None, stage=None, ref_status=None, engine="miti", record=True,
):
    """Persist through the same native create, claim and finish transactions as the worker."""
    run_id = hashlib.sha256(f"{rid}|{sid}|{combo_key}|{repeat}|{attempt}".encode()).hexdigest()[:32]
    repo = services.repository
    doc = repo.get_run(rid)
    cell = EvalCell(
        cell_id=run_id, eval_run_id=rid, sid=sid, engine=engine, combo_key=combo_key,
        repeat=repeat, git_sha=doc["engine_git_sha"],
        route_snapshot=RouteSnapshot.model_validate(doc["route_snapshot"]),
    )
    assert repo._insert_cell(cell)
    now = datetime.now(UTC)
    if status != "pending":
        assert repo.claim_cell(run_id, "test-worker", now, now + timedelta(minutes=15)) == "claimed"
        if stage:
            repo.cells.document(run_id).update({"run_info": {"stage": stage}})
        if status != "running":
            pointer = pack(services.blobs, f"eval-reports/{run_id}/report.json", report) if report else None
            assert repo.finish_cell(run_id, "test-worker", 1, {
                "status": status, "report": None if pointer else report,
                "report_pointer": pointer.model_dump() if pointer else None,
                "usage": usage or {}, "error": {"code": error} if error else None,
            })
    if record:
        doc["sessions"][sid]["runs"].append({
            "run_id": run_id, "combo_key": combo_key, "engine": engine, "repeat": repeat,
            "attempt": attempt, "status": ref_status or status,
            **({"error": error} if error else {}),
        })
        repo.update_run(rid, {"sessions": doc["sessions"]})
    return run_id


def done(services, rid, sid, combo_key, sc, repeat=0, **kw):
    return put_run(services, rid, sid, combo_key, repeat, report=lean_report(sc), **kw)


def detail(c, rid):
    response = c.get(f"/v1/runs/{rid}", headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def units_of(body, **match):
    return [u for u in body["units"] if all(u.get(k) == v for k, v in match.items())]


def two_session_services(services):
    source = read_json(services.datasets, "datasets/synthetic/manifest.json")
    source["sessions"].append({**deepcopy(source["sessions"][0]), "session_id": "two"})
    write_json(services.datasets, "datasets/synthetic/manifest.json", source)
    other = read_json(services.datasets, "datasets/synthetic/one/transcript.json")
    other["turns"][0]["text"] = "a distinct opening " + "actual speech " * 30
    write_json(services.datasets, "datasets/synthetic/two/transcript.json", other)
