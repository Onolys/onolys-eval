"""Write a synthetic compare scenario (`fixtures/compare/<name>.json`) into the real stores.

Every document is written with the functions the application uses: `ensure_session` imports each
session, `build_run_doc` and `plan_cells` plan the grid, and the cell functions create, claim,
retry and finish each cell the way the scheduler and the cell worker do. The compare reads then
run through the real `ServiceEvalRunSource`; nothing here replaces application logic.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta

from compare import builder
from onolys_api.data.blobs import pack
from onolys_engine import Route

from onolys_eval_backend.constants import REPORT_PREFIX
from onolys_eval_backend.costs import PriceBook
from onolys_eval_backend.eval_cells import EvalCell, RouteSnapshot
from onolys_eval_backend.eval_group import build_run_doc, session_entry
from onolys_eval_backend.eval_sessions import SessionSource, canonical_sha256, ensure_session
from onolys_eval_backend.matrix import combo_key
from onolys_eval_backend.scheduler.plan import plan_cells, run_id_for

CREATED_AT = "2026-11-20T10:00:00+00:00"
OWNER = "synthetic-worker"
LEASE = timedelta(minutes=15)
WORKERS = 8


def when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


@dataclass
class Seeded:
    """One scenario written to the stores: its ids, in the order the scenario lists them."""
    services: object
    scenario: dict
    eval_run_id: str
    sids: list[str]

    @property
    def labels(self) -> dict[str, str]:
        """Readable dataset session name per internal session id."""
        return {sid: spec["dataset_session_id"]
                for sid, spec in zip(self.sids, self.scenario["sessions"], strict=True)}

    @property
    def keys(self) -> list[str]:
        """The compare combo keys (`engine|combo_key`) in plan order."""
        keys = [f"{cell['engine']}|{cell['combo_key']}" for cell in self.plan]
        return list(dict.fromkeys(keys))

    @property
    def plan(self) -> list[dict]:
        return plan_cells({"engines": self.scenario["engines"], "combos": self.scenario["combos"],
                           "repeats": self.scenario["repeats"]})

    def key(self, engine: str, letter: str) -> str:
        return f"{engine}|{builder.combo_key(letter)}"

    def cell_id(self, session: int, engine: str, letter: str, repeat: int = 0,
                attempt: int = 0) -> str:
        plan = {"engine": engine, "combo_key": builder.combo_key(letter), "repeat": repeat}
        return run_id_for(self.eval_run_id, self.sids[session], plan, attempt)


def _route(spec: dict) -> dict:
    route = Route(litellm_id=spec["litellm_id"], extra_params={"reasoning_effort": spec["effort"]})
    return RouteSnapshot(route=route).model_dump()


def _import_session(services, scenario, rid, order, spec, with_gold):
    base = f"datasets/{rid}/{spec['dataset_session_id']}"
    services.datasets.write_json(f"{base}/transcript.json", spec["transcript"])
    gold_path = None
    if with_gold and spec["gold"] is not None:
        gold_path = f"{base}/gold.json"
        services.datasets.write_json(gold_path, spec["gold"])
    return ensure_session(services, SessionSource(
        dataset_id=scenario["dataset_id"], dataset_session_id=spec["dataset_session_id"],
        source="dataset", title=spec["title"], transcript_path=f"{base}/transcript.json",
        gold_path=gold_path, change_goal=scenario["change_goal"], coded_span=spec["coded_span"],
        language=scenario["language"]))


def record_cell(services, rid, sid, plan, attempt, outcome, resolved):
    """Create, claim and finish one cell. A later attempt of a plan cell has been claimed again
    after a retry, as a worker does; the claim count is what `eval_view` reports as the attempt."""
    repository = services.repository
    if outcome["status"] == "cancelled":
        return None  # cancelled before admission: the group keeps only its ref
    cell = EvalCell(
        cell_id=run_id_for(rid, sid, plan, attempt), eval_run_id=rid, sid=sid,
        engine=plan["engine"], combo_key=plan["combo_key"], repeat=plan["repeat"],
        route_snapshot=RouteSnapshot.model_validate(resolved[plan["combo_key"]]),
        git_sha="synthetic")
    assert repository.create_cell(cell)
    claimed_at = when(outcome["started"]) or when(CREATED_AT)
    claims = attempt + 1
    for claim in range(1, claims + 1):
        assert repository.claim_cell(cell.cell_id, OWNER, claimed_at, claimed_at + LEASE) == "claimed"
        if claim < claims:
            assert repository.retry_cell(cell.cell_id, OWNER, claim)
    if outcome["status"] in ("done", "failed"):
        report, usage = outcome["report"], outcome["usage"] or {}
        pointer = pack(services.blobs, (
            f"{REPORT_PREFIX}/{cell.cell_id}/{claims}/{canonical_sha256(report)}.json"),
            report) if report is not None else None
        ended = when(outcome["ended"])
        assert repository.finish_cell(cell.cell_id, OWNER, claims, {
            "status": outcome["status"], "usage": usage,
            "error": {"code": outcome["error"]} if outcome["error"] else None,
            "report": None if pointer else report,
            "report_pointer": pointer.model_dump() if pointer else None,
            "timing": {"elapsed_s": (ended - claimed_at).total_seconds()},
            "run_info": {"engine": plan["engine"]},
        }, now=ended)
    return cell.cell_id


def ref(cell_id, plan, attempt, outcome):
    ref = {"run_id": cell_id, "combo_key": plan["combo_key"], "engine": plan["engine"],
           "repeat": plan["repeat"], "attempt": attempt, "status": outcome["status"]}
    if outcome["error"]:
        ref["error"] = outcome["error"]
    return ref


def _outcomes(scenario, sids):
    """{(sid, engine, combo_key, repeat): [attempt outcomes in order]} for every recorded cell."""
    by_label = {spec["dataset_session_id"]: sid
                for sid, spec in zip(sids, scenario["sessions"], strict=True)}
    grouped = {}
    for cell in scenario["cells"]:
        if cell["status"] == "queued":
            continue  # never admitted: no ref and no document
        for engine in cell["engines"]:
            key = (by_label[cell["session"]], engine, cell["combo"], cell["repeat"])
            grouped.setdefault(key, []).append(cell)
    return {key: sorted(cells, key=lambda c: c["attempt"]) for key, cells in grouped.items()}


def seed(services, scenario: dict, *, eval_run_id: str | None = None,
         with_gold: bool = True) -> Seeded:
    """Write `scenario` (an unmodified or edited copy of a fixtures/compare file) into the stores."""
    rid = eval_run_id or scenario["eval_run_id"]
    services.prices = PriceBook(scenario["prices"])
    repository = services.repository
    specs = scenario["sessions"]
    with ThreadPoolExecutor(WORKERS) as pool:
        sids = list(pool.map(
            lambda item: _import_session(services, scenario, rid, *item, with_gold),
            enumerate(specs)))
    entries = {}
    for order, (sid, spec) in enumerate(zip(sids, specs, strict=True)):
        transcript_sha = repository.get_session(sid).transcript_ref.sha256
        entries[sid] = session_entry(spec["dataset_session_id"], order, transcript_sha)
    combos = [{key: c[key] for key in ("model", "tier", "effort")} for c in scenario["combos"]]
    resolved = {combo_key(c): _route(spec) for c, spec in zip(combos, scenario["combos"], strict=True)}
    engines = scenario["engines"]
    plan = plan_cells({"engines": engines, "combos": combos, "repeats": scenario["repeats"]})
    doc = build_run_doc(
        name=scenario["name"], description=None, input={"dataset_id": scenario["dataset_id"]},
        created_by="synthetic@example.test", created_at=CREATED_AT, launch_id=rid,
        engine=engines[0], combo=combos[0], combo_key=combo_key(combos[0]),
        route_snapshot=resolved[combo_key(combos[0])], repeats=scenario["repeats"],
        eval_git_sha="synthetic", protocol_version="1", engine_version=1,
        engine_git_sha="a" * 40, change_goal=scenario["change_goal"],
        language=scenario["language"], coded_span=None, sessions=entries,
        total_units=len(sids) * len(plan))
    # Interim: multi-engine scenario grid until Tasks 2-3 (single-combo scheduler) land.
    doc.update(engines=engines, combos=combos,
               saved_config={"base_preset": "default", "resolved_combos": resolved})
    repository.create_group(rid, {**doc, "eval_run_id": rid})

    recorded = _outcomes(scenario, sids)
    jobs = [(sid, p, attempt, outcome) for sid in sids for p in plan
            for attempt, outcome in enumerate(recorded.get((sid, p["engine"], p["combo_key"],
                                                            p["repeat"]), []))]
    with ThreadPoolExecutor(WORKERS) as pool:
        ids = list(pool.map(
            lambda job: record_cell(services, rid, job[0], job[1], job[2], job[3], resolved),
            jobs))
    counts = {"done": 0, "failed": 0, "cancelled": 0}
    for (sid, p, attempt, outcome), cell_id in zip(jobs, ids, strict=True):
        entries[sid]["runs"].append(ref(cell_id, p, attempt, outcome))
    for sid in sids:
        entry = entries[sid]
        for p in plan:
            last = next((r for r in reversed(entry["runs"]) if (r["engine"], r["combo_key"],
                         r["repeat"]) == (p["engine"], p["combo_key"], p["repeat"])), None)
            if last and last["status"] in counts:
                counts[last["status"]] += 1
        entry["cursor"] = sum(1 for p in plan if any(
            (r["engine"], r["combo_key"], r["repeat"], r["status"] in counts)
            == (p["engine"], p["combo_key"], p["repeat"], True) for r in entry["runs"]))
        entry["state"] = "done" if entry["cursor"] >= len(plan) else "pending"
        running = next((r["run_id"] for r in entry["runs"] if r["status"] == "running"), None)
        entry["active_run_id"] = running
        if running:
            entry["state"] = "running"
    finished = scenario["status"] not in ("queued", "running")
    repository.update_run(rid, {
        "sessions": entries, "status": scenario["status"],
        "cancelled_at": scenario["cancelled_at"],
        "cancel_requested": scenario["cancelled_at"] is not None,
        "done_units": counts["done"], "failed_units": counts["failed"],
        "cancelled_units": counts["cancelled"], "completed_units": counts["done"] + counts["failed"],
        **({"finished_at": CREATED_AT} if finished else {}),
    })
    return Seeded(services, scenario, rid, sids)
