"""Eval run creation: import sessions once, write the grouping doc, enqueue tick 1."""

import logging
import os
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
    """Create the eval run's grouping doc and enqueue tick 1.
    No per-cell docs are created here; the scheduler admits them.

    Sessions and complete execution routes are pinned once. Reruns reuse the saved
    immutable snapshots after verifying their transcript content.
    """
    choices = set(EVALUATION_IDS)
    if any(e != "human" and e not in choices for e in body.engines):
        raise ValueError("Unknown engine")
    models = services.models
    engines = list(body.engines)
    ref = body.input

    # Pure and IO-free: an oversized run is rejected before anything is read or written.
    plan_units(
        [{"session_id": str(i)} for i in range(len(ref.session_ids or [ref.upload_id]))],
        engines,
        validate_selection(
            {m.id: {t.id: list(t.efforts) for t in m.tiers.values()} for m in models.values()},
            body.selection.model_dump(),
            any(e != "human" for e in engines),
        )[0],
        body.repeats,
    )

    sources = None
    if pinned is not None:
        sessions_in = pinned_sessions(services, body, pinned)
        all_gold = all(gold is not None for *_, gold in sessions_in)
    else:
        sources = dataset_sources(services, body, engines) if ref.dataset_id else (
            upload_sources(services, body)
        )
        all_gold = all(has_gold for _, has_gold in sources)
    if ref.dataset_id and "human" not in engines and all_gold:
        # Gold is compared on read; sessions without gold simply run without a reference.
        engines.append("human")
    if "human" in engines and not all_gold:
        raise RunInputError("Human requires gold.")
    combos, dropped = validate_selection(
        {m.id: {t.id: list(t.efforts) for t in m.tiers.values()} for m in models.values()},
        body.selection.model_dump(),
        any(e != "human" for e in engines),
    )
    n_sessions = len(sources) if sources is not None else len(sessions_in)
    plan_units([{"session_id": str(i)} for i in range(n_sessions)], engines, combos,
                      body.repeats)
    if sources is not None and any(e.startswith("oneshot") for e in engines):
        if any(not (src.change_goal or "").strip() for src, _ in sources):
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
        for source, _ in sources:
            sid = ensure_session(services, source)
            session = services.repository.get_session(sid)
            sha = session.transcript_ref.sha256
            sessions_in.append((sid, source.dataset_session_id, sha, session.gold_ref))
        if "human" in engines and any(gold is None for *_, gold in sessions_in):
            raise RunInputError("Human requires gold.")

    # Interim expansion (Task 3 owns launch expansion): one run doc per engine x combo.
    launch_id = uuid4().hex
    identity = engine_identity()
    rids = []
    for engine in (e for e in engines if e != "human"):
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
                eval_git_sha=_git_sha(),
                protocol_version=str(Engine.load(engine).protocol().version),
                change_goal=body.change_goal,
                language=body.language,
                coded_span=body.coded_span,
                sessions={
                    sid: session_entry(dataset_session_id, order, sha)
                    for order, (sid, dataset_session_id, sha, _) in enumerate(sessions_in)
                },
                total_units=n_sessions * body.repeats,
                **identity,
            )
            doc["eval_run_id"] = rid
            services.repository.create_group(rid, doc)
            rids.append(rid)
            _enqueue_tick(services, rid)
    rid = rids[0]
    return rid, services.repository.get_run(rid)["status"]
