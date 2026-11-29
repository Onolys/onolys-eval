"""Project eval-owned sessions and cells into the public unit and compare views."""

import hashlib
import json
import logging

from onolys_api.data.blobs import BlobNotFoundError
from onolys_eval.adapters import report_scores
from onolys_eval.gold import Gold
from onolys_eval.metrics.comparison import gold_scores

from onolys_eval_backend.constants import ZERO_USAGE
from onolys_eval_backend.scheduler.plan import plan_cells

logger = logging.getLogger(__name__)


def human_unit_id(sid: str) -> str:
    return f"human-{sid}"


def placeholder_unit_id(sid: str, cell: dict, attempt: int = 0) -> str:
    raw = f"{sid}|{cell['engine']}|{cell['combo_key']}|{cell['repeat']}|{attempt}"
    return "cell-" + hashlib.sha256(raw.encode()).hexdigest()[:24]


def _ordered_sessions(doc):
    return sorted(doc["sessions"].items(), key=lambda item: item[1]["order"])


def _gold_ref(services, sid):
    session = services.repository.get_session(sid)
    return session.gold_ref.model_dump() if session and session.gold_ref else None


def load_gold(services, sid: str) -> dict | None:
    ref = _gold_ref(services, sid)
    if ref is None:
        return None
    try:
        return json.loads(services.blobs.get_bytes(ref["path"]))
    except (BlobNotFoundError, ValueError):
        return None


def load_report(services, cell: dict) -> dict | None:
    return services.repository.get_report(cell["run_id"]) if cell.get("run_id") else None


def _cells(services, doc):
    native = {cell.cell_id: cell
              for cell in services.repository.list_cells(doc["eval_run_id"])}
    out = []
    for sid, entry in _ordered_sessions(doc):
        gold_ref = _gold_ref(services, sid)
        for plan in plan_cells(doc):
            refs = [ref for ref in entry["runs"]
                    if (ref["engine"], ref["combo_key"], ref["repeat"])
                    == (plan["engine"], plan["combo_key"], plan["repeat"])]
            if not refs:
                refs = [{"run_id": None, "attempt": 0, "status": "queued"}]
            for ref in refs:
                cell = native.get(ref["run_id"])
                usage = cell.usage if cell else None
                route = doc["saved_config"]["resolved_combos"][plan["combo_key"]]["route"]
                price = services.prices.estimate(usage or {}, route["litellm_id"]).cost_usd
                projected = {
                    "sid": sid, "dataset_session_id": entry["dataset_session_id"],
                    "engine": plan["engine"], "combo_key": plan["combo_key"],
                    "repeat": plan["repeat"], "attempt": max(cell.attempt - 1, 0) if cell else 0,
                    "run_id": ref["run_id"],
                    "status": ("queued" if cell.status == "pending" else cell.status)
                    if cell else ref["status"],
                    "started": cell.started.isoformat() if cell and cell.started else None,
                    "ended": cell.ended.isoformat() if cell and cell.ended else None,
                    "error": cell.error if cell else (
                        {"code": ref["error"]} if ref.get("error") else None),
                    "run_info": {**cell.run_info, "usage": {**ZERO_USAGE, **(usage or {})},
                                 "cost_usd_est": price} if cell else None,
                    "gold_ref": gold_ref,
                }
                out.append((projected, plan, entry, cell))
    return out


def list_cells(services, eval_run_id: str, doc: dict | None = None) -> list[dict]:
    doc = doc if doc is not None else services.repository.get_run(eval_run_id)
    return [item[0] for item in _cells(services, doc)] if doc else []


def _scores(services, cell):
    try:
        report = load_report(services, cell)
        if report is not None:
            return report_scores(report).model_dump(mode="json"), []
    except (KeyError, ValueError, TypeError):
        logger.warning("scores_unavailable", extra={"json_fields": {"cell_id": cell["run_id"]}})
    return None, ["Scores unavailable: the report could not be scored."]


def _human_unit(services, sid, entry):
    gold = load_gold(services, sid)
    unit = {
        "unit_id": human_unit_id(sid), "session_id": entry["dataset_session_id"],
        "run_id": None, "prod_session_id": sid, "attempt": 0, "final": True,
        "engine": "human", "combo": None, "combo_key": None, "repeat": None,
        "status": "done" if gold is not None else "failed",
        "error": None if gold is not None else {"code": "gold_unavailable"},
        "run_info": {"usage": dict(ZERO_USAGE)}, "cost_usd_est": 0.0,
    }
    if gold is not None:
        unit["scores"] = gold_scores(Gold.model_validate(gold)).model_dump(mode="json")
    return unit


def live_counts(units):
    finals = [unit for unit in units if unit["engine"] != "human" and unit["final"]]
    return {"running_units": sum(unit["status"] == "running" for unit in finals),
            "queued_units": sum(unit["status"] == "queued" for unit in finals)}


def build_units(services, doc):
    triples = _cells(services, doc)
    units = []
    for sid, entry in _ordered_sessions(doc):
        if "human" in doc["engines"]:
            units.append(_human_unit(services, sid, entry))
        for cell, plan, _, native in (item for item in triples if item[0]["sid"] == sid):
            unit = {
                "unit_id": cell["run_id"] or placeholder_unit_id(sid, cell),
                "session_id": cell["dataset_session_id"], "run_id": cell["run_id"],
                "prod_session_id": sid, "attempt": cell["attempt"], "final": True,
                "engine": cell["engine"], "combo": plan["combo"], "combo_key": cell["combo_key"],
                "repeat": cell["repeat"], "status": cell["status"], "error": cell["error"],
                "started": cell["started"], "ended": cell["ended"], "run_info": cell["run_info"],
                "cost_usd_est": (cell["run_info"] or {}).get("cost_usd_est"),
            }
            if cell["status"] == "running":
                unit["stage"] = native.run_info.get("stage") or "starting"
            if cell["status"] == "done":
                unit["scores"], warnings = _scores(services, cell)
                if warnings:
                    unit["warnings"] = warnings
            units.append(unit)
    return units


def output_for(services, doc, unit_id):
    sessions = doc["sessions"]
    if unit_id.startswith("human-"):
        sid = unit_id[len("human-"):]
        return load_gold(services, sid) if sid in sessions else None
    cell = services.repository.get_cell(unit_id)
    if cell is None or cell.eval_run_id != doc["eval_run_id"] or cell.sid not in sessions:
        return None
    return services.repository.get_report(unit_id)
