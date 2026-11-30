"""Deterministic identities and expansion of one eval group's cell plan."""
import hashlib


def plan_cells(doc: dict) -> list[dict]:
    """Per-session plan, the same for every session: the run's one engine and combo, per repeat."""
    return [
        {"engine": doc["engine"], "combo": dict(doc["combo"]), "combo_key": doc["combo_key"],
         "repeat": repeat}
        for repeat in range(doc["repeats"])
    ]


def cell_key(sid: str, cell: dict) -> str:
    return f"{sid}|{cell['engine']}|{cell['combo_key']}|{cell['repeat']}"


def run_id_for(eval_run_id: str, sid: str, cell: dict, attempt: int) -> str:
    """Deterministic: a crash between creating a cell and recording it is recovered."""
    raw = f"{eval_run_id}|{sid}|{cell['engine']}|{cell['combo_key']}|{cell['repeat']}|{attempt}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def provider_of(doc: dict) -> str:
    """First segment of the run's resolved `litellm_id` (`<provider>/<tier>`)."""
    return doc["route_snapshot"]["route"]["litellm_id"].split("/")[0]


def cell_refs(entry: dict, cell: dict) -> list[dict]:
    return [
        r for r in entry["runs"]
        if r["combo_key"] == cell["combo_key"] and r["repeat"] == cell["repeat"]
        and r.get("engine") == cell["engine"]
    ]
