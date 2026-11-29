"""Deterministic identities and expansion of one eval group's cell plan."""
import hashlib

from onolys_eval_backend.matrix import combo_key


def plan_cells(doc: dict) -> list[dict]:
    """Per-session plan, the same for every session: engine, combo (combo-major), repeat."""
    return [
        {"engine": engine, "combo": dict(combo), "combo_key": combo_key(combo), "repeat": repeat}
        for engine in doc["engines"]
        if engine != "human"
        for combo in doc["combos"]
        for repeat in range(doc["repeats"])
    ]


def cell_key(sid: str, cell: dict) -> str:
    return f"{sid}|{cell['engine']}|{cell['combo_key']}|{cell['repeat']}"


def run_id_for(eval_run_id: str, sid: str, cell: dict, attempt: int) -> str:
    """Deterministic: a crash between creating a cell and recording it is recovered."""
    raw = f"{eval_run_id}|{sid}|{cell['engine']}|{cell['combo_key']}|{cell['repeat']}|{attempt}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def provider_of(doc: dict, cell: dict) -> str:
    """First segment of the cell's resolved `litellm_id` (`<provider>/<tier>`)."""
    route = doc["saved_config"]["resolved_combos"][cell["combo_key"]]["route"]
    return route["litellm_id"].split("/")[0]


def _cell_refs(entry: dict, cell: dict) -> list[dict]:
    return [
        r for r in entry["runs"]
        if r["combo_key"] == cell["combo_key"] and r["repeat"] == cell["repeat"]
        and r.get("engine") == cell["engine"]
    ]


