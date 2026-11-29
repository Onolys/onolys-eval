"""Durable eval scheduling uses real Firestore claims and the public fixture client."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from native_helpers import create_cell, source
from onolys_engine import FixtureClient, fixture_client
from onolys_eval.summary.run_report import parse_report

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.constants import EVALUATIONS
from onolys_eval_backend.eval_group import build_group_doc, session_entry
from onolys_eval_backend.eval_scheduler import run_tick
from onolys_eval_backend.eval_sessions import ensure_session
from onolys_eval_backend.matrix import combo_key
from onolys_eval_backend.scheduler.recovery import _recover_cell, run_sweep
from onolys_eval_backend.scheduler.routes import route_snapshot

pytestmark = pytest.mark.emulator


def group(services, engines=EVALUATIONS):
    sid = ensure_session(services, source(services))
    session = services.repository.get_session(sid)
    model = next(iter(services.models.values()))
    tier = next(iter(model.tiers.values()))
    combo = {"model": model.id, "tier": tier.id, "effort": tier.default_effort}
    rid = uuid4().hex
    doc = build_group_doc(
        name="Synthetic", description=None, input={"upload_id": "synthetic"},
        created_by="allowed@example.test", created_at=datetime.now(UTC).isoformat(),
        engines=list(engines), selection={}, combos=[combo], repeats=1, base_preset="default",
        resolved_combos={combo_key(combo): route_snapshot(services, "default", combo).model_dump()},
        engine_versions=dict.fromkeys(engines, "4.2.1"), engine_git_sha="test-sha",
        change_goal="Synthetic goal", language="en", coded_span=None,
        sessions={sid: session_entry("one", 0, session.transcript_ref.sha256)},
        total_units=len(engines), human_units=0,
    )
    services.repository.create_group(rid, {**doc, "eval_run_id": rid})
    return rid


def tick(services, rid):
    return run_tick(services, rid, services.repository.get_run(rid)["tick_seq"])


def reply(request):
    payload = json.loads(request.messages[-1].content)
    turns = payload.get("turns", payload.get("clinician_turns", []))
    response = {
        "volleys": [{"volley_id": volley, "utterances": []}
                    for volley in dict.fromkeys(t["volley_id"] for t in turns if "volley_id" in t)],
        "globals": {key: {"score": 3, "reason": "Synthetic limited evidence.",
                          "evidence": [], "poor_practice_cited": []}
                    for key in ("cct", "sst", "partnership", "empathy")},
        "tips": [],
    }
    return {key: value for key, value in response.items() if key in request.response_model.model_fields}


def test_all_three_evaluations_finish_without_product_sessions(native_services):
    services = native_services
    rid = group(services)
    executor = CellWorker(services.repository, services.config,
                          llm_factory=lambda cell: FixtureClient(replies=reply))
    tick(services, rid)
    for evaluation in EVALUATIONS:
        cell = next(c for c in services.repository.list_cells(rid) if c.status == "pending")
        assert cell.engine == evaluation
        assert asyncio.run(executor.execute(cell.cell_id)) == "done"
        assert parse_report(evaluation, {"report": services.repository.get_report(cell.cell_id)}).status == "ok"
        tick(services, rid)
    saved = services.repository.get_run(rid)
    assert saved["status"] == "done" and saved["done_units"] == 3
    assert len(services.repository.list_cells(rid)) == 3
    assert not list(services.repository.client.collection("sessions").limit(1).stream())


def test_terminal_provider_failure_does_not_create_a_paid_retry(native_services):
    services = native_services
    rid = group(services, ("miti",))
    tick(services, rid)
    cell = services.repository.list_cells(rid)[0]
    executor = CellWorker(services.repository, services.config,
                          llm_factory=lambda cell: fixture_client("miti", "code"))
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    tick(services, rid)
    assert services.repository.get_run(rid)["status"] == "failed"
    assert tick(services, rid) == "noop"
    assert len(services.repository.list_cells(rid)) == 1
    assert services.repository.get_cell(cell.cell_id).attempt == 1


def test_cancel_preserves_an_inflight_result_and_stops_new_admissions(native_services):
    services = native_services
    rid = group(services)
    tick(services, rid)
    cell = services.repository.list_cells(rid)[0]

    def cancel_then_reply(request):
        services.repository.cancel_run(rid)
        return reply(request)

    executor = CellWorker(services.repository, services.config,
                          llm_factory=lambda cell: FixtureClient(replies=cancel_then_reply))
    assert asyncio.run(executor.execute(cell.cell_id)) == "done"
    tick(services, rid)
    saved = services.repository.get_run(rid)
    assert saved["status"] == "partial"
    assert saved["done_units"] == 1 and saved["cancelled_units"] == 2
    assert len(services.repository.list_cells(rid)) == 1


def test_expired_cell_lease_gets_a_new_queue_identity(native_services):
    services = native_services
    cell = create_cell(services)
    now = datetime.now(UTC)
    assert services.repository.claim_cell(
        cell.cell_id, "crashed", now - timedelta(seconds=10), now - timedelta(seconds=1)
    ) == "claimed"
    services.queue.enqueue("cell", {"cell_id": cell.cell_id}, task_id=f"{cell.cell_id}-attempt-1")
    _recover_cell(services, services.repository.get_cell(cell.cell_id))
    tasks = services.queue.transport.pending
    assert len(tasks) == 2
    assert tasks[1].task_id.startswith(f"{cell.cell_id}-attempt-2-recover-")
    assert tasks[1].payload == {"cell_id": cell.cell_id}


def test_provider_capacity_is_shared_across_groups(native_services):
    services = native_services
    groups = [group(services, ("miti",)) for _ in range(services.config.max_per_provider + 1)]
    for rid in groups:
        tick(services, rid)
    assert not services.repository.list_cells(groups[-1])
    first = services.repository.list_cells(groups[0])[0]
    executor = CellWorker(services.repository, services.config,
                          llm_factory=lambda cell: FixtureClient(replies=reply))
    assert asyncio.run(executor.execute(first.cell_id)) == "done"
    tick(services, groups[0])
    tick(services, groups[-1])
    assert len(services.repository.list_cells(groups[-1])) == 1


def test_sweep_pages_active_groups_and_queues_a_bounded_continuation(native_services):
    services = native_services
    stamp = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    for _ in range(52):
        services.repository.create_group(uuid4().hex, {
            "created_at": stamp, "status": "queued", "tick_seq": 1,
        })
    assert run_sweep(services) == 50
    continuation = next(t for t in services.queue.transport.pending if t.kind == "sweep")
    assert run_sweep(services, continuation.payload["cursor"]) == 2
    assert sum(t.kind == "tick" for t in services.queue.transport.pending) == 52
