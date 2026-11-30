"""Create a launch by pinning its sessions and queuing each run."""

import logging
import os
from datetime import UTC, datetime
from uuid import uuid4

from onolys_engine import ConfigError, Engine, InputError
from onolys_eval.constants import EVALUATION_IDS
from pydantic import TypeAdapter

from onolys_eval_backend.constants import ModelKind
from onolys_eval_backend.eval_cells import RouteSnapshot
from onolys_eval_backend.eval_group import build_run_doc, session_entry
from onolys_eval_backend.eval_sessions import (
    EvalSession,
    canonical_bytes,
    canonical_sha256,
    ensure_session,
)
from onolys_eval_backend.matrix import (
    combo_key,
    plan_units,
    validate_selection,
)
from onolys_eval_backend.runs.models import (
    DuplicateRuns,
    InputRef,
    ModelKindMismatch,
    RunInputError,
    SavedInputUnavailable,
)
from onolys_eval_backend.runs.sources import dataset_sources, pinned_sessions, upload_sources
from onolys_eval_backend.runs.versions import engine_identity
from onolys_eval_backend.scheduler.routes import route_snapshot

logger = logging.getLogger(__name__)
_model_kind_adapter = TypeAdapter(ModelKind)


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


def _session_set(sessions: list[EvalSession]) -> str:
    identities = [
        (
            session.source,
            session.dataset_id if session.source == "dataset" else session.dataset_session_id,
            session.dataset_session_id,
            session.transcript_ref.sha256,
            session.gold_ref.sha256 if session.gold_ref else None,
        )
        for session in sessions
    ]
    return canonical_sha256(sorted(identities, key=canonical_bytes))


def _run_doc(
    settings, *, engine, combo, model_kind: ModelKind, snapshot, provenance, launch_id, created_by,
    sessions: list[EvalSession],
    session_set_hash,
):
    ref = settings["input"]
    input_id = "dataset_id" if "dataset_id" in ref else "upload_id"
    execution = {
        field: settings[field] for field in ("repeats", "change_goal", "language", "coded_span")
    }
    # Cells use the normalized inputs pinned on each session.
    session_settings = {
        session.dataset_session_id: {
            "change_goal": session.change_goal,
            "language": session.language,
            "coded_span": session.coded_span.model_dump() if session.coded_span else None,
        }
        for session in sessions
    }
    dedupe_key = canonical_sha256({
        "input": {input_id: ref[input_id]},
        "session_set_hash": session_set_hash,
        "engine": engine,
        "engine_version": provenance["engine_version"],
        "route_alias": snapshot.alias,
        "repeats": execution["repeats"],
        "session_settings": session_settings,
    })
    doc = build_run_doc(
        name=settings["name"],
        description=settings["description"],
        input=ref,
        created_by=created_by,
        created_at=now(),
        launch_id=launch_id,
        engine=engine,
        combo=combo,
        combo_key=combo_key(combo),
        model_kind=model_kind,
        route_snapshot=snapshot.model_dump(mode="json"),
        sessions=_session_entries(sessions),
        total_units=len(sessions) * execution["repeats"],
        **execution,
        **provenance,
    )
    return {**doc, "session_set_hash": session_set_hash, "dedupe_key": dedupe_key}


def _session_entries(sessions: list[EvalSession]) -> dict:
    return {
        session.sid: session_entry(
            session.dataset_session_id, order, session.transcript_ref.sha256
        )
        for order, session in enumerate(sessions)
    }


def _persist_run(services, doc):
    rid = uuid4().hex
    services.repository.create_group(rid, {**doc, "eval_run_id": rid})
    _enqueue_tick(services, rid)
    return {
        "run_id": rid,
        "engine": doc["engine"],
        "combo_key": doc["combo_key"],
        "status": services.repository.get_run(rid)["status"],
    }


def _check_model_kind(engine_name: str, engine: Engine, model_id: str, kind: ModelKind) -> None:
    combo = engine.combo
    if combo is None:
        raise ConfigError(f"Evaluation {engine_name!r} has no model kind.")
    try:
        combo.check_kind(kind)
    except InputError:
        raise ModelKindMismatch(engine_name, model_id) from None


def create_run(services, config, body, created_by):
    """Pin sessions, check all combinations for duplicates, then create and queue the runs."""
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

    loaded_engines = {name: Engine.load(name) for name in engines}
    model_kinds = {model_id: models[model_id].kind for model_id in body.selection.models}
    for name, engine in loaded_engines.items():
        for model_id, model_kind in model_kinds.items():
            _check_model_kind(name, engine, model_id, model_kind)

    sources = dataset_sources(services, body) if ref.dataset_id else upload_sources(services, body)
    if any(e.startswith("oneshot") for e in engines) and any(
        not (src.change_goal or "").strip() for src in sources
    ):
        raise RunInputError("A change goal is required for the one-shot engine.")

    snapshots = [route_snapshot(services, config.default_preset, combo) for combo in combos]
    sessions = [
        services.repository.get_session(ensure_session(services, source)) for source in sources
    ]
    session_set_hash = _session_set(sessions)
    launch_id = uuid4().hex
    provenance = {**engine_identity(), "eval_git_sha": _git_sha()}
    settings = body.model_dump()
    settings["input"] = ref.model_dump(exclude_none=True)
    docs = []
    for name, engine in loaded_engines.items():
        protocol_version = str(engine.protocol().version)
        for combo, snapshot in zip(combos, snapshots, strict=True):
            docs.append(_run_doc(
                settings, engine=name, combo=combo,
                model_kind=model_kinds[combo["model"]], snapshot=snapshot,
                provenance={**provenance, "protocol_version": protocol_version},
                launch_id=launch_id, created_by=created_by,
                sessions=sessions, session_set_hash=session_set_hash,
            ))

    # Check the whole launch before writing its first run. Concurrent launches may both pass.
    if not body.allow_duplicates:
        keys = dict.fromkeys(doc["dedupe_key"] for doc in docs)
        matches = [
            match for key in keys for match in services.repository.find_duplicate_runs(key)
        ]
        if matches:
            raise DuplicateRuns(matches)
    return launch_id, [_persist_run(services, doc) for doc in docs]


def rerun_saved(services, saved, body, created_by):
    """Queue one fresh run with the saved route and verified pinned sessions."""
    ref = InputRef.model_validate(saved["input"])
    name = saved["engine"]
    engine = Engine.load(name)
    combo = saved["combo"]
    model_id = combo["model"]
    if not isinstance(model_id, str) or not model_id:
        raise ValueError("Invalid saved model ID.")
    model_kind = _model_kind_adapter.validate_python(saved["model_kind"])
    _check_model_kind(name, engine, model_id, model_kind)

    sessions = pinned_sessions(services, ref, saved.get("sessions") or {})
    session_set_hash = _session_set(sessions)
    if session_set_hash != saved["session_set_hash"]:
        raise SavedInputUnavailable("The saved input sessions have changed. Create a new run.")
    snapshot = RouteSnapshot.model_validate(saved["route_snapshot"])
    provenance = {
        **engine_identity(),
        "eval_git_sha": _git_sha(),
        "protocol_version": str(engine.protocol().version),
    }
    settings = saved if body is None else {**saved, **body.model_dump(exclude_unset=True)}
    launch_id = uuid4().hex
    doc = _run_doc(
        settings, engine=name, combo=combo, model_kind=model_kind, snapshot=snapshot,
        provenance=provenance, launch_id=launch_id, created_by=created_by,
        sessions=sessions, session_set_hash=session_set_hash,
    )
    return {"launch_id": launch_id, **_persist_run(services, doc)}
