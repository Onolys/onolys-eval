"""Real fixture-engine execution and Firestore claim fencing for native eval cells."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from helpers.native import create_cell
from onolys_engine import Engine, fixture_client

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.eval_cells import RouteSnapshot

pytestmark = pytest.mark.emulator


def worker(services, **kwargs):
    return CellWorker(
        services.repository, services.config,
        llm_factory=lambda cell: fixture_client(cell.engine), **kwargs,
    )


def test_real_fixture_engine_finishes_native_cell_once(native_services, caplog):
    services = native_services
    cell = create_cell(services)
    executor = worker(services)
    with caplog.at_level("INFO"):
        assert asyncio.run(executor.execute(cell.cell_id)) == "done"
    logged = [r.json_fields for r in caplog.records if hasattr(r, "json_fields")]
    assert {f["run_id"] for f in logged} == {cell.cell_id}
    result = services.repository.get_cell(cell.cell_id)
    assert result.status == "done" and result.attempt == 1
    assert result.report or result.report_pointer
    assert services.repository.get_report(cell.cell_id)["run_info"]["evaluation"]["code_version"] == "test-sha"
    assert result.usage["calls"] > 0 and result.timing["elapsed_s"] >= 0
    assert result.lease_owner is None and result.lease_until is None
    assert asyncio.run(executor.execute(cell.cell_id)) == "terminal"
    assert services.repository.get_cell(cell.cell_id).attempt == 1


def test_fixture_failure_is_terminal_and_contains_only_safe_error_code(native_services):
    services = native_services
    cell = create_cell(services)
    executor = CellWorker(
        services.repository, services.config,
        llm_factory=lambda cell: fixture_client(cell.engine, "code"),
    )
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = services.repository.get_cell(cell.cell_id)
    assert saved.status == "failed" and saved.report is None
    assert set(saved.error) == {"code"}
    assert asyncio.run(executor.execute(cell.cell_id)) == "terminal"


def test_actual_engine_schema_failure_never_persists_invalid_output(native_services, tmp_path):
    services = native_services
    cell = create_cell(services)
    schema = tmp_path / "schema.json"
    schema.write_text(json.dumps({"type": "object", "required": ["impossible-required-field"]}))
    real = Engine.load("miti")
    altered = Engine(real.folder, replace(real.pipeline, output_schema=str(schema)), real.protocol())
    executor = worker(services, engine_loader=lambda evaluation: altered)
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = services.repository.get_cell(cell.cell_id)
    assert saved.error == {"code": "output_invalid"}
    assert saved.report is None and saved.report_pointer is None


def test_expired_claim_recovery_fences_old_owner_and_attempt(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    start = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "old", start, start + timedelta(seconds=1)) == "claimed"
    assert repo.claim_cell(cell.cell_id, "duplicate", start, start + timedelta(seconds=1)) == "busy"
    later = start + timedelta(seconds=2)
    assert repo.claim_cell(cell.cell_id, "new", later, later + timedelta(seconds=30)) == "claimed"
    assert not repo.finish_cell(cell.cell_id, "old", 1, {"status": "done"}, now=later)
    assert not repo.finish_cell(cell.cell_id, "new", 1, {"status": "done"}, now=later)
    assert repo.finish_cell(cell.cell_id, "new", 2, {"status": "failed"}, now=later)
    saved = repo.get_cell(cell.cell_id)
    assert saved.attempt == 2 and saved.retry == 1 and saved.status == "failed"


def test_expired_owner_cannot_finish_even_before_a_replacement_claim(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    start = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "old", start, start + timedelta(seconds=1)) == "claimed"
    assert not repo.finish_cell(
        cell.cell_id, "old", 1, {"status": "done"}, now=start + timedelta(seconds=2)
    )


def test_cell_plan_duplicates_check_pivots_and_cancel_blocks_admission(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    assert repo._insert_cell(cell)
    with pytest.raises(ValueError, match="identity"):
        repo._insert_cell(cell.model_copy(update={"combo_key": "other"}))
    repo.cancel_run(cell.eval_run_id)
    rejected = cell.model_copy(update={"cell_id": cell.cell_id + "new"})
    assert repo._insert_cell(rejected) is False
    assert asyncio.run(worker(native_services).execute(cell.cell_id)) == "terminal"
    assert repo.get_cell(cell.cell_id).status == "cancelled"


def test_parent_deletion_prevents_orphan_paid_execution(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    repo.delete_run(cell.eval_run_id)
    assert asyncio.run(worker(native_services).execute(cell.cell_id)) == "terminal"
    assert repo.get_cell(cell.cell_id).attempt == 0


def test_versioned_route_snapshot_has_content_derived_alias(native_services):
    cell = create_cell(native_services)
    snapshot = cell.route_snapshot
    same = RouteSnapshot.model_validate(snapshot.model_dump(mode="json"))
    other = RouteSnapshot(route=replace(snapshot.route, timeout_s=snapshot.route.timeout_s + 1))
    assert snapshot.alias == same.alias and snapshot.alias != other.alias


def test_real_router_failure_is_terminal_without_scheduler_retry_state(native_services):
    from litellm.types.router import Deployment
    from onolys_engine import Route

    services = native_services
    cell = create_cell(services, route_snapshot=RouteSnapshot(route=Route(
        litellm_id="openai/gpt-4o-mini", max_retries=0,
    )))
    executor = CellWorker(
        services.repository, services.config.model_copy(update={"internal_retries": 0})
    )
    shared = executor.llm_router
    # LiteLLM's documented string failure hook is copied safely by the real Router.
    shared.add_deployment(Deployment(
        model_name=cell.route_snapshot.alias,
        litellm_params={
            "model": "openai/gpt-4o-mini", "api_key": "offline-test-key",
            "mock_response": "litellm.InternalServerError",
        },
        model_info={"id": cell.route_snapshot.alias},
    ))
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = services.repository.get_cell(cell.cell_id)
    assert saved.status == "failed" and saved.attempt == 1
    assert saved.error == {"code": "run_failed"}
    assert saved.usage["calls"] >= 1
    assert saved.report is None and saved.report_pointer is None
    assert executor.llm_router is shared
    assert asyncio.run(executor.execute(cell.cell_id)) == "terminal"
    assert services.repository.get_cell(cell.cell_id).attempt == 1


@pytest.mark.parametrize("parent_status", [None, "done", "partial", "failed", "cancelled", "deleting"])
def test_completion_cannot_write_after_parent_is_missing_or_inactive(native_services, parent_status):
    repo = native_services.repository
    cell = create_cell(native_services)
    now = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "worker", now, now + timedelta(minutes=15)) == "claimed"
    before = repo.get_cell(cell.cell_id).model_dump()
    if parent_status is None:
        repo.delete_run(cell.eval_run_id)
    else:
        repo.update_run(cell.eval_run_id, {"status": parent_status})
    assert not repo.finish_cell(cell.cell_id, "worker", 1, {
        "status": "done", "report": {"retained": "paid output"},
    })
    assert repo.get_cell(cell.cell_id).model_dump() == before


def test_live_completion_keeps_report_after_parent_cancellation_request(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    now = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "worker", now, now + timedelta(minutes=15)) == "claimed"
    assert repo.cancel_run(cell.eval_run_id)
    report = {"retained": "paid output"}
    assert repo.finish_cell(cell.cell_id, "worker", 1, {"status": "done", "report": report})
    saved = repo.get_cell(cell.cell_id)
    assert saved.status == "done" and saved.report == report
