"""Group rollups and cancellation account for each terminal cell once."""
from onolys_eval_backend.constants import TERMINAL_CELL_STATES as RUN_TERMINAL
from onolys_eval_backend.scheduler.plan import cell_key, cell_refs
from onolys_eval_backend.scheduler.recovery import utc_now


def _advance(entry: dict, cells: list[dict]) -> None:
    """Step the cursor over cancelled cells; the session is done past the last cell."""
    skipped = set(entry.get("skipped_idx", []))
    while entry["cursor"] in skipped:
        entry["cursor"] += 1
    if entry["cursor"] >= len(cells):
        entry["state"] = "done"


def fail_cell(doc: dict, entry: dict, cell: dict, cells: list[dict], code: str) -> None:
    """Fail one cell after its bounded scheduler error budget."""
    ref = next((r for r in entry["runs"] if r["run_id"] == entry["active_run_id"]), None) \
        if entry["active_run_id"] else None
    if ref is None:
        ref = {"run_id": None, "combo_key": cell["combo_key"], "engine": cell["engine"],
               "repeat": cell["repeat"], "attempt": len(cell_refs(entry, cell))}
        entry["runs"].append(ref)
    ref.update(status="failed", error=code)
    entry["active_run_id"] = None
    entry["state"] = "pending"
    entry["cursor"] += 1
    doc["completed_units"] += 1
    doc["failed_units"] += 1
    _advance(entry, cells)


def _add_usage(total: dict, usage: dict | None) -> dict:
    usage = usage or {}
    keys = ("input_tokens", "output_tokens", "calls")
    out = {k: total.get(k, 0) + (usage.get(k) or 0) for k in keys}
    old, new = total.get("cost_usd"), usage.get("cost_usd")
    out["cost_usd"] = old + new if old is not None and new is not None else None
    return out


def _cost(services, run, litellm_id: str) -> tuple[float, bool]:
    usage = run.usage or {}
    try:
        estimate = services.prices.estimate(usage, litellm_id)
    except Exception:  # missing or broken price data must never block accounting
        return (usage.get("cost_usd") or 0.0), usage.get("cost_usd") is None
    return (estimate.cost_usd or 0.0), estimate.cost_usd is None


def fold_session(services, doc: dict, sid: str, cells: list[dict], run=None) -> None:
    """Account for one terminal native cell exactly once under the group lease."""
    entry = doc["sessions"][sid]
    run = run or services.repository.get_cell(entry["active_run_id"])
    if run is None or run.status not in RUN_TERMINAL:
        return
    cell = cells[entry["cursor"]]
    ref = next(r for r in entry["runs"] if r["run_id"] == run.cell_id)
    ref["status"] = run.status
    if run.error:
        ref["error"] = run.error["code"]
    route = doc["saved_config"]["resolved_combos"][cell["combo_key"]]["route"]
    cost, unpriced = _cost(services, run, route["litellm_id"])
    doc["usage"] = _add_usage(doc["usage"], run.usage)
    doc["cost_usd_est"] = doc.get("cost_usd_est", 0) + cost
    doc["unpriced_units"] = doc.get("unpriced_units", 0) + int(unpriced)
    entry["active_run_id"] = None
    entry["state"] = "pending"
    entry["cursor"] += 1
    doc["completed_units"] += int(run.status != "cancelled")
    doc["done_units"] += int(run.status == "done")
    doc["failed_units"] += int(run.status == "failed")
    doc["cancelled_units"] += int(run.status == "cancelled")
    _advance(entry, cells)


def record_started(entry, cell, run_id, attempt):
    entry["runs"].append({
        "run_id": run_id, "combo_key": cell["combo_key"], "engine": cell["engine"],
        "repeat": cell["repeat"], "attempt": attempt, "status": "running",
    })
    entry["active_run_id"] = run_id
    entry["state"] = "running"


def rollup(doc: dict) -> None:
    if doc["completed_units"] + doc["cancelled_units"] < doc["total_units"]:
        return
    # Public counters include the auto-completed Human gold refs. Status describes AI work.
    human = len(doc["sessions"]) if "human" in doc["engines"] else 0
    done = doc["done_units"] - human
    if doc.get("cancel_requested"):
        doc["status"] = "partial" if done else "cancelled"
    elif done == doc["total_units"] - human:
        doc["status"] = "done"
    elif done:
        doc["status"] = "partial"
    elif doc["cancelled_units"] and not doc["failed_units"]:
        doc["status"] = "cancelled"  # cancel: no run done, even if in-flight ones failed
    else:
        doc["status"] = "failed"
    doc["finished_at"] = utc_now().isoformat()


def cancel_cells(doc: dict, cells: list[dict]) -> None:
    """Cancel only work that has not started; preserve every in-flight result."""
    for sid, entry in doc["sessions"].items():
        if sid in doc.get("_unreadable_sessions", set()):
            continue
        gone = set(entry.setdefault("skipped_idx", []))
        start = entry["cursor"] + int(bool(entry["active_run_id"]))
        for idx in range(start, len(cells)):
            if idx in gone:
                continue
            cell = cells[idx]
            entry["runs"].append({
                "run_id": None, "combo_key": cell["combo_key"], "engine": cell["engine"],
                "repeat": cell["repeat"], "attempt": 0, "status": "cancelled", "error": "cancelled",
            })
            entry["skipped_idx"].append(idx)
            doc["cells_wait"].pop(cell_key(sid, cell), None)
            doc["cancelled_units"] += 1
        if not entry["active_run_id"]:
            _advance(entry, cells)


STATE_KEYS = (
    "sessions", "cells_wait", "usage", "cost_usd_est", "unpriced_units", "completed_units",
    "done_units", "failed_units", "cancelled_units", "status",
    )

