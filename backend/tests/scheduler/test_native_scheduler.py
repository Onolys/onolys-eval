"""Durable eval scheduling uses real Firestore claims and the public fixture client."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from helpers.native import create_cell
from helpers.scheduler import group, reply, tick
from onolys_engine import FixtureClient, fixture_client
from onolys_eval.constants import EVALUATION_IDS
from onolys_eval.summary.run_report import parse_report

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.scheduler.recovery import recover_cell, run_sweep

pytestmark = pytest.mark.emulator



def jev_reply(request):
    answers = {}
    for question in request.questions:
        choice = "none" if question.name == "code" else "3"
        answers[question.name] = {"choice": choice, "probabilities": {choice: 1.0}}
    return answers


@pytest.mark.parametrize("evaluation", EVALUATION_IDS)
def test_each_evaluation_finishes_without_product_sessions(native_services, evaluation):
    services = native_services
    is_jev = evaluation == "miti-jev"
    # The shared transcript exceeds Jev's 20-minute limit, so use only its opening turns.
    rid = group(services, evaluation, repeats=3, model_id="typesafe" if is_jev else None,
                coded_end_turn=10 if is_jev else None)
    executor = CellWorker(services.repository, services.config,
                          llm_factory=lambda cell: FixtureClient(replies=jev_reply if is_jev else reply))
    tick(services, rid)
    for _ in range(3):
        cell = next(c for c in services.repository.list_cells(rid) if c.status == "pending")
        assert cell.engine == evaluation
        assert asyncio.run(executor.execute(cell.cell_id)) == "done"
        report = services.repository.get_report(cell.cell_id)
        assert parse_report(evaluation, {"report": report}, run_id=cell.cell_id).status == "ok"
        tick(services, rid)
    saved = services.repository.get_run(rid)
    assert saved["status"] == "done" and saved["done_units"] == 3
    assert len(services.repository.list_cells(rid)) == 3
    assert not list(services.repository.client.collection("sessions").limit(1).stream())


def test_terminal_provider_failure_does_not_create_a_paid_retry(native_services):
    services = native_services
    rid = group(services)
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
    rid = group(services, repeats=3)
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
    recover_cell(services, services.repository.get_cell(cell.cell_id))
    tasks = services.queue.transport.pending
    assert len(tasks) == 2
    assert tasks[1].task_id.startswith(f"{cell.cell_id}-attempt-2-recover-")
    assert tasks[1].payload == {"cell_id": cell.cell_id}


def test_provider_capacity_is_shared_across_groups(native_services):
    services = native_services
    groups = [group(services) for _ in range(services.config.max_per_provider + 1)]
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
