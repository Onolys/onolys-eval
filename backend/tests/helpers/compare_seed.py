"""Seed synthetic compare scenarios through the real launch, scheduler and worker."""

import asyncio
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime
from types import SimpleNamespace

import pytest
from compare import builder
from google.api_core.exceptions import ServiceUnavailable
from helpers.dataset_seed import write_dataset
from helpers.scripted_reply import ScriptedFixture

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.costs import PriceBook
from onolys_eval_backend.runs import create
from onolys_eval_backend.runs.models import RunRequest
from onolys_eval_backend.scheduler import admission, recovery, state, tick
from onolys_eval_backend.scheduler.plan import provider_of, run_id_for

CREATED_AT = "2026-11-20T10:00:00+00:00"


def when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


@dataclass
class Seeded:
    """One scenario written to the stores: its ids, in the order the scenario lists them."""
    services: object
    scenario: dict
    eval_run_id: str
    sids: list[str]
    run_ids: dict[tuple[str, str], str]

    @property
    def items(self) -> list[str]:
        return list(self.labels)

    @property
    def labels(self) -> dict[str, str]:
        """Readable dataset session name per public Compare ID."""
        return {f"item:{spec['dataset_session_id']}": spec["dataset_session_id"]
                for spec in self.scenario["sessions"]}

    @property
    def keys(self) -> list[str]:
        """The compare keys in engine and combo plan order."""
        return list(self.run_ids.values())

    def key(self, engine: str, letter: str) -> str:
        return self.run_ids[engine, builder.combo_key(letter)]

    def cell_id(self, session: int, engine: str, letter: str, repeat: int = 0,
                attempt: int = 0) -> str:
        plan = {"engine": engine, "combo_key": builder.combo_key(letter), "repeat": repeat}
        return run_id_for(self.key(engine, letter), self.sids[session], plan, attempt)


def _pad_span(spec, clinician_minimum):
    """Give MITI enough speaker turns and distinct volleys for the scripted counts."""
    span = spec["coded_span"]
    turns = spec["transcript"]["turns"]
    start, end = span["start_turn"], span["end_turn"]
    counts = {role: sum(t["role"] == role for t in turns[start:end])
              for role in ("clinician", "client")}
    subject = max(0, clinician_minimum - counts["clinician"])
    other = max(subject - 1, 3 - counts["client"])
    padding = []
    for i in range(max(subject, other)):
        for role, speaker, n in (("clinician", "A", subject), ("client", "B", other)):
            if i < n:
                text = (f"Synthetic clinician padding {i}." if role == "clinician"
                        else "Synthetic client padding turn.")
                padding.append({"id": f"padding-{role}-{i}", "text": text,
                                "speaker": speaker, "role": role,
                                "start_ms": None, "end_ms": None})
    turns[end:end] = padding
    span["end_turn"] += len(padding)
    if spec["gold"] is not None and spec["gold"]["coded_span"] == {"start_turn": start,
                                                                  "end_turn": end}:
        spec["gold"]["coded_span"] = dict(span)


def _code_family(code):
    # These pairs share one slot per volley under the MITI coding rules.
    return {"cr": "sr", "persuade_permission": "persuade"}.get(code, code)


def _spread_counts(spec, reports):
    """Space synthetic count-only examples across legal, independently scorable volleys."""
    required = 5
    for report in reports:
        totals = defaultdict(int)
        for item in report["behaviours"]:
            totals[_code_family(item["item_id"])] += len(item["instances"])
        required = max(required, max(totals.values(), default=0))
    _pad_span(spec, required)
    span = spec["coded_span"]
    turns = [t for t in spec["transcript"]["turns"][span["start_turn"]:span["end_turn"]]
             if t["role"] == "clinician"]
    for report in reports:
        next_by_family = defaultdict(int)
        for item in report["behaviours"]:
            family = _code_family(item["item_id"])
            for instance in item["instances"]:
                instance["turn_id"] = turns[next_by_family[family]]["id"]
                next_by_family[family] += 1


def _script_inputs(scenario):
    """Adapt projected report examples into valid launch inputs and located quotes."""
    scenario = deepcopy(scenario)
    if scenario["repeats"] == 2:
        scenario["repeats"] = 3
        scenario["cells"] += [{**deepcopy(c), "repeat": 2} for c in scenario["cells"]
                              if c["repeat"] == 1]

    specs = {spec["dataset_session_id"]: spec for spec in scenario["sessions"]}
    reports = defaultdict(list)
    for cell in scenario["cells"]:
        if cell["report"] and "behaviours" in cell["report"]:
            reports[cell["session"]].append(cell["report"])
    for sid, spec in specs.items():
        labels = (spec.get("gold") or {}).get("utterance_codes")
        if not labels:
            _spread_counts(spec, reports[sid])
        elif "miti" in scenario["engines"]:
            _pad_span(spec, 5)
        if scenario["scenario"] == "annomi_partial":
            for report in reports[sid]:
                for item in report["behaviours"]:
                    matches = [row["turn_id"] for row in labels if item["item_id"] in row["codes"]]
                    for instance, turn_id in zip(item["instances"], matches, strict=False):
                        instance["turn_id"] = turn_id
    # Several projected behaviours can claim the same whole turn. Give each proposed
    # utterance a distinct substring so the real engine can assign it a location.
    turns = {sid: {t["id"]: t for t in spec["transcript"]["turns"]}
             for sid, spec in specs.items()}
    original = {sid: {tid: t["text"] for tid, t in by_turn.items()}
                for sid, by_turn in turns.items()}
    for cell in scenario["cells"]:
        sid = cell["session"]
        per_turn = defaultdict(list)
        for item in (cell["report"] or {}).get("behaviours", []):
            for instance in item["instances"]:
                per_turn[instance["turn_id"]].append(instance)
        for tid, instances in per_turn.items():
            turn = turns[sid][tid]
            text = original[sid][tid]
            existing = sorted(instances, key=lambda instance: instance["start"])
            if all(0 <= item["start"] < item["end"] <= len(text)
                   and text[item["start"]:item["end"]] == item["quote"]
                   and (not i or existing[i - 1]["end"] <= item["start"])
                   for i, item in enumerate(existing)):
                continue
            for index, instance in enumerate(instances):
                quote = text if index == 0 else f"Synthetic statement {tid}-{index}."
                if index:
                    text += " "
                instance.update(start=len(text) if index else 0, quote=quote)
                if index:
                    text += quote
                instance["end"] = len(text)
            if len(text) > len(turn["text"]):
                turn["text"] = text
    return scenario


def _models(services, combos):
    """Build fixture capabilities without changing the production route resolution."""
    defaults = services.models
    models = {}
    for combo in combos:
        model_id, tier, effort = (combo[k] for k in ("model", "tier", "effort"))
        provider = combo["litellm_id"].split("/")[0]
        base = models.get(model_id) or defaults.get(model_id) or next(iter(defaults.values()))
        template = next(iter(base.tiers.values()))
        fixture_tier = replace(template, id=tier, efforts=(effort,), default_effort=effort)
        tiers = models[model_id].tiers if model_id in models else {}
        models[model_id] = replace(base, id=model_id, provider=provider,
                                   tiers={**tiers, tier: fixture_tier})
    return models


def _create_runs(services, scenario, prefix, engine_version):
    combos = scenario["combos"]
    body = RunRequest(
        name=scenario["name"], language=scenario["language"], repeats=scenario["repeats"],
        input={"dataset_id": scenario["dataset_id"],
               "session_ids": [s["dataset_session_id"] for s in scenario["sessions"]]},
        engines=scenario["engines"], allow_duplicates=True,
        selection={plural: list(dict.fromkeys(combo[key] for combo in combos))
                   for plural, key in (("models", "model"), ("tiers", "tier"), ("efforts", "effort"))},
    )
    n = len(combos) * len(body.engines)
    # Stable public ids and dates keep snapshots readable and exercise versioned compare labels.
    ids = iter([prefix, prefix, *(f"{prefix}-{i}" for i in range(1, n))])
    provenance = create.engine_identity()
    if engine_version is not None:
        provenance["engine_version"] = engine_version
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(services, "models", _models(services, combos))
        patch.setattr(create, "uuid4", lambda: SimpleNamespace(hex=next(ids)))
        patch.setattr(create, "now", lambda: CREATED_AT)
        patch.setattr(create, "engine_identity", lambda: provenance)
        config = services.config.model_copy(update={"default_preset": "default"})
        _, runs = create.create_run(services, config, body, "synthetic@example.test")
    return {(run["engine"], run["combo_key"]): run["run_id"] for run in runs}


def _outcomes(scenario, engine, combo):
    by_cell = defaultdict(list)
    for cell in scenario["cells"]:
        if cell["combo"] == combo and engine in cell["engines"]:
            by_cell[cell["session"], cell["repeat"]].append(cell)
    return {key: sorted(cells, key=lambda c: c["attempt"]) for key, cells in by_cell.items()}


async def _execute(services, cell, outcomes) -> datetime | None:
    outcome = outcomes[-1]
    status = outcome["status"]
    started = when(outcome.get("started")) or when(CREATED_AT)
    ended = when(outcome.get("ended")) or started
    stamps = iter([started] * len(outcomes) + [ended])
    deliveries = iter(outcomes)
    stopped = asyncio.Event() if status == "running" else None

    def llm_factory(saved):
        delivery = next(deliveries)
        if delivery is not outcome:
            # Paid provider failures are terminal. A retry of the same cell is a
            # queue redelivery after a transient storage failure.
            raise ServiceUnavailable("Synthetic storage interruption")
        return ScriptedFixture(saved.engine, report=delivery.get("report"),
                               usage=delivery.get("usage"), error=delivery.get("error"),
                               stopped=stopped)

    worker = CellWorker(services.repository, services.config,
                        llm_factory=llm_factory, clock=lambda: next(stamps))
    for _ in outcomes[:-1]:
        with pytest.raises(ServiceUnavailable):
            await worker.execute(cell.cell_id)
    if stopped is None:
        result = await worker.execute(cell.cell_id)
        assert result == status, services.repository.get_cell(cell.cell_id)
        return ended
    task = asyncio.create_task(worker.execute(cell.cell_id))
    waiting = asyncio.create_task(stopped.wait())
    try:
        done, _ = await asyncio.wait({task, waiting}, return_when=asyncio.FIRST_COMPLETED)
        assert waiting in done, task.result()
    finally:
        task.cancel()
        waiting.cancel()
        await asyncio.gather(task, waiting, return_exceptions=True)
    return None


async def _consume(services, jobs, rollup_at: datetime) -> datetime:
    # Keep concurrent emulator calls bounded even when a fixture admits hundreds of cells.
    for start in range(0, len(jobs), 32):
        completed = await asyncio.gather(*(
            _execute(services, cell, outcomes) for cell, outcomes in jobs[start:start + 32]
        ))
        for ended in completed:
            if ended is not None:
                rollup_at = max(rollup_at, ended)
    return rollup_at


def _drive(services, scenario, rid, outcomes):
    repository = services.repository
    cancel_at = scenario["cancelled_at"]
    launch_at = when(CREATED_AT)
    rollup_at = launch_at
    expected = {key for key, deliveries in outcomes.items()
                if deliveries[-1]["status"] in {"done", "failed", "running"}}
    # Limit admissions in one-round interrupted fixtures, so unstarted cells have no doc.
    saved = repository.get_run(rid)
    holders = repository.get_slots(provider_of(saved))["holders"]
    interrupted = scenario["repeats"] == 1 and (cancel_at or scenario["status"] == "running")
    capacity = len(holders) + (len(expected) if interrupted else len(saved["sessions"]))
    tasks = services.queue.transport.pending
    observed = set()
    sid_labels = {sid: entry["dataset_session_id"]
                  for sid, entry in saved["sessions"].items()}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(services, "config", services.config.model_copy(
            update={"max_per_provider": max(1, capacity)}))
        # Keep recovery on its fixed clock while cancellation and rollup follow completed work.
        patch.setattr(recovery, "utc_now", lambda: launch_at)
        for module in (admission, state):
            patch.setattr(module, "utc_now", lambda: rollup_at)
        while True:
            if cancel_at and expected <= observed:
                assert repository.cancel_run(rid, at=cancel_at)
                rollup_at = max(rollup_at, when(cancel_at))
            doc = repository.get_run(rid)
            if doc["status"] not in {"queued", "running"}:
                return
            delivery = next(task for task in tasks if task.kind == "tick"
                            and task.payload == {"eval_run_id": rid, "n": doc["tick_seq"]})
            tasks.remove(delivery)
            assert tick.run_tick(services, rid, delivery.payload["n"]) == "ran"
            jobs = []
            for cell in repository.list_cells(rid):
                key = sid_labels[cell.sid], cell.repeat
                if cell.status != "pending":
                    continue
                if key not in expected:
                    if cancel_at or scenario["status"] == "running":
                        continue
                    deliveries = [{"status": "failed", "error": "invalid_output"}]
                else:
                    deliveries = outcomes[key]
                cell_task = next(task for task in tasks if task.kind == "cell"
                                 and task.payload["cell_id"] == cell.cell_id)
                tasks.remove(cell_task)
                jobs.append((cell, deliveries))
                observed.add(key)
            if jobs:
                rollup_at = asyncio.run(_consume(services, jobs, rollup_at))
            elif scenario["status"] == "running" and expected <= observed:
                return
            elif repository.get_run(rid)["status"] in {"queued", "running"}:
                raise AssertionError(f"Compare fixture stalled in {rid}: {expected - observed}")


def seed(services, scenario: dict, *, eval_run_id: str | None = None,
         with_gold: bool = True, engine_version: int | None = 1) -> Seeded:
    """Import the dataset, launch the real grid, and consume its queued work."""
    scenario = _script_inputs(scenario)
    prefix = eval_run_id or scenario["eval_run_id"]
    services.prices = PriceBook(scenario["prices"])
    write_dataset(services, scenario["dataset_id"], scenario["sessions"],
                  change_goal=scenario["change_goal"], with_gold=with_gold)
    run_ids = _create_runs(services, scenario, prefix, engine_version)
    first = services.repository.get_run(prefix)
    sids = sorted(first["sessions"], key=lambda sid: first["sessions"][sid]["order"])
    for (engine, combo), rid in run_ids.items():
        _drive(services, scenario, rid, _outcomes(scenario, engine, combo))
    return Seeded(services, scenario, prefix, sids, run_ids)
