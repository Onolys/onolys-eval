"""Create a launch by pinning its sessions and queuing each run."""

import logging
import os
from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

from onolys_engine import Engine
from onolys_eval.constants import EVALUATION_IDS

from onolys_eval_backend.eval_cells import RouteSnapshot
from onolys_eval_backend.eval_group import build_run_doc, session_entry
from onolys_eval_backend.eval_sessions import (
    ensure_session,
)
from onolys_eval_backend.matrix import (
    combo_key,
    plan_units,
    validate_selection,
)
from onolys_eval_backend.runs.models import RunInputError
from onolys_eval_backend.runs.sources import dataset_sources, pinned_sessions, upload_sources
from onolys_eval_backend.runs.versions import engine_identity
from onolys_eval_backend.scheduler.routes import route_snapshot

logger = logging.getLogger(__name__)


def now():
    return datetime.now(UTC).isoformat()


def _git_sha():
    # Deploy builds inject GIT_SHA; source checkouts resolve git without a shell.
    value = os.environ.get("GIT_SHA") or os.environ.get("COMMIT_SHA")
    if value:
        return value
    import subprocess

    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL, timeout=2
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _enqueue_tick(services, rid):
    try:
        services.queue.enqueue(
            "tick", {"eval_run_id": rid, "n": 1}, task_id=f"{rid}-tick-1"
        )
    except Exception as exc:
        # No exc_info: the JSON log filter reduces exception records to the class name. The
        # message of a Cloud Tasks API error carries no run content, so log it (bounded).
        logger.error(
            "tick_enqueue_failed: %s: %s",
            type(exc).__name__,
            str(exc)[:200],
            extra={"json_fields": {"eval_run_id": rid}},
        )
        services.repository.update_run(
            rid, {"status": "failed", "finished_at": now(), "error": {"code": "enqueue_failed"}}
        )


def create_run(
    services, config, body, created_by, *, pinned=None, saved_config=None
):
    """Expand a launch into one run doc per engine x combo and enqueue one tick each.

    Sessions and complete execution routes are pinned once and shared by the launch. No launch
    doc is written (the shared `launch_id` is a tag) and no per-cell docs are created here;
    the scheduler admits them. Human is never a run. Returns (launch_id, [{run_id, engine,
    combo_key, status}]).
    """
    choices = set(EVALUATION_IDS)
    engines = list(body.engines)
    if any(e not in choices for e in engines):
        raise ValueError("Unknown engine")
    models = services.models
    ref = body.input
    combos, _dropped = validate_selection(
        {m.id: {t.id: list(t.efforts) for t in m.tiers.values()} for m in models.values()},
        body.selection.model_dump(),
    )

    # Pure and IO-free: an oversized launch is rejected before anything is read or written.
    n_requested = len(ref.session_ids or [ref.upload_id])
    plan_units([{"session_id": str(i)} for i in range(n_requested)], engines, combos, body.repeats)

    sources = None
    if pinned is not None:
        sessions_in = pinned_sessions(services, body, pinned)
    else:
        sources = dataset_sources(services, body) if ref.dataset_id else (
            upload_sources(services, body)
        )
    if sources is not None and any(e.startswith("oneshot") for e in engines):
        if any(not (src.change_goal or "").strip() for src in sources):
            # The one-shot schema requires a non-empty change_goal; fail now, not per run.
            raise RunInputError("A change goal is required for the one-shot engine.")

    base = (saved_config or {}).get("base_preset") or config.default_preset
    previous = (saved_config or {}).get("resolved_combos") or {}
    resolved_combos = {
        combo_key(c): (
            RouteSnapshot.model_validate(previous[combo_key(c)])
            if combo_key(c) in previous else route_snapshot(services, base, c)
        ).model_dump(mode="json")
        for c in combos
    }

    if sources is not None:
        sessions_in = []
        for source in sources:
            sid = ensure_session(services, source)
            session = services.repository.get_session(sid)
            sha = session.transcript_ref.sha256
            sessions_in.append((sid, source.dataset_session_id, sha, session.gold_ref))

    launch_id = uuid4().hex
    identity = engine_identity()
    sessions = {
        sid: session_entry(dataset_session_id, order, sha)
        for order, (sid, dataset_session_id, sha, _) in enumerate(sessions_in)
    }
    eval_git_sha = _git_sha()
    runs = []
    for engine in engines:
        protocol_version = str(Engine.load(engine).protocol().version)
        for combo in combos:
            rid = uuid4().hex
            key = combo_key(combo)
            doc = build_run_doc(
                name=body.name,
                description=body.description,
                input=ref.model_dump(exclude_none=True),
                created_by=created_by,
                created_at=now(),
                launch_id=launch_id,
                engine=engine,
                combo=combo,
                combo_key=key,
                route_snapshot=resolved_combos[key],
                repeats=body.repeats,
                eval_git_sha=eval_git_sha,
                protocol_version=protocol_version,
                change_goal=body.change_goal,
                language=body.language,
                coded_span=body.coded_span,
                sessions=deepcopy(sessions),
                total_units=len(sessions) * body.repeats,
                **identity,
            )
            doc["eval_run_id"] = rid
            services.repository.create_group(rid, doc)
            _enqueue_tick(services, rid)
            runs.append({
                "run_id": rid,
                "engine": engine,
                "combo_key": key,
                "status": services.repository.get_run(rid)["status"],
            })
    return launch_id, runs
