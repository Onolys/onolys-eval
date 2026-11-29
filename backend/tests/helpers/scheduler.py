"""Native group plans and worker completions for emulator-backed scheduler tests."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from native_helpers import source

from onolys_eval_backend.constants import EVALUATIONS
from onolys_eval_backend.eval_group import build_group_doc, session_entry
from onolys_eval_backend.eval_scheduler import run_tick
from onolys_eval_backend.eval_sessions import ensure_session
from onolys_eval_backend.matrix import combo_key
from onolys_eval_backend.scheduler.routes import route_snapshot


def group(services, engines=EVALUATIONS, *, sessions=1, repeats=1):
    entries = {}
    for order in range(sessions):
        sid = ensure_session(services, source(services))
        session = services.repository.get_session(sid)
        entries[sid] = session_entry(str(order), order, session.transcript_ref.sha256)
    model = next(iter(services.models.values()))
    tier = next(iter(model.tiers.values()))
    combo = {"model": model.id, "tier": tier.id, "effort": tier.default_effort}
    rid = uuid4().hex
    doc = build_group_doc(
        name="Synthetic", description=None, input={"upload_id": "synthetic"},
        created_by="allowed@example.test", created_at=datetime.now(UTC).isoformat(),
        engines=list(engines), selection={}, combos=[combo], repeats=repeats, base_preset="default",
        resolved_combos={combo_key(combo): route_snapshot(services, "default", combo).model_dump()},
        engine_versions=dict.fromkeys(engines, "4.2.1"), engine_git_sha="test-sha",
        change_goal="Synthetic goal", language="en", coded_span=None,
        sessions=entries,
        total_units=sessions * repeats * len(engines), human_units=0,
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



def finish(services, cell, status="done", *, error=None, usage=None, report=None):
    now = datetime.now(UTC)
    assert services.repository.claim_cell(cell.cell_id, "test-worker", now,
                                          now + timedelta(minutes=15)) == "claimed"
    assert services.repository.finish_cell(cell.cell_id, "test-worker", cell.attempt + 1, {
        "status": status, "error": {"code": error} if error else None,
        "usage": usage or {}, "report": report,
    })


def provider(services, rid):
    saved = services.repository.get_run(rid)["saved_config"]["resolved_combos"]
    return next(iter(saved.values()))["route"]["litellm_id"].split("/")[0]
