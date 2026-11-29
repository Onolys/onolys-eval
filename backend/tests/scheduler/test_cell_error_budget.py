"""Unexpected scheduler storage failures are isolated per cell with a bounded budget."""

import pytest
from helpers.scheduler import finish, group, tick

from onolys_eval_backend.constants import HANDLER_ERROR_LIMIT
from onolys_eval_backend.scheduler import tick as tick_module

pytestmark = pytest.mark.emulator


def test_persistent_admission_failure_exhausts_only_that_cells_budget(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",), sessions=2)
    sid = next(iter(s.repository.get_run(rid)["sessions"]))
    admit = s.repository.admit_cell

    def broken(group_id, owner, cell):
        if cell.sid == sid:
            raise ValueError("Synthetic malformed plan")
        return admit(group_id, owner, cell)

    monkeypatch.setattr(s.repository, "admit_cell", broken)
    for _ in range(HANDLER_ERROR_LIMIT):
        tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["failed_units"] == 1
    assert saved["sessions"][sid]["runs"][-1]["error"] == "scheduler_error"
    [other] = s.repository.list_cells(rid)
    finish(s, other)
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "partial" and saved["done_units"] == 1


def test_terminal_fold_failure_does_not_block_other_sessions(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",), sessions=2)
    tick(s, rid)
    cells = s.repository.list_cells(rid)
    for cell in cells:
        finish(s, cell, usage={"calls": 1, "cost_usd": .1})
    fold = tick_module.fold_session

    def broken(services, doc, sid, *args):
        if sid == cells[0].sid:
            raise ValueError("Synthetic projection problem")
        return fold(services, doc, sid, *args)

    monkeypatch.setattr(tick_module, "fold_session", broken)
    tick(s, rid)
    assert s.repository.get_run(rid)["done_units"] == 1
    monkeypatch.setattr(tick_module, "fold_session", fold)
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "done" and saved["done_units"] == 2
    assert saved["usage"]["calls"] == 2 and saved["cost_usd_est"] == .2


def test_pricing_failure_does_not_block_terminal_accounting(native_services, monkeypatch):
    s = native_services
    rid = group(s, ("miti",))
    tick(s, rid)
    finish(s, s.repository.list_cells(rid)[0], usage={"cost_usd": .5, "calls": 1})

    def broken(*args):
        raise ValueError("Synthetic invalid pricing")

    monkeypatch.setattr(s.prices, "estimate", broken)
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "done" and saved["cost_usd_est"] == .5
    assert saved["unpriced_units"] == 0
