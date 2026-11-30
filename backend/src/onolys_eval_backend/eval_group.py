"""The `eval_runs/{id}` doc: one engine x one combo, the rollup record of a run.

Run refs are embedded (no units subcollection). The doc is bounded by `MAX_UNITS` cells x at
most 8 attempts, which stays well under Firestore's 1 MiB document limit.
"""

from onolys_eval_backend.constants import ZERO_USAGE, ModelKind


def session_entry(dataset_session_id: str, order: int, transcript_sha256: str) -> dict:
    return {
        "dataset_session_id": dataset_session_id,
        "order": order,
        "transcript_sha256": transcript_sha256,  # pinned: rerun refuses a changed transcript
        "cursor": 0,
        "active_run_id": None,
        "state": "pending",
        "runs": [],  # [{run_id, combo_key, repeat, attempt, status}]
    }


def build_run_doc(
    *,
    name,
    description,
    input,  # noqa: A002
    created_by,
    created_at,
    launch_id,
    engine,
    combo,
    combo_key,
    model_kind: ModelKind,
    route_snapshot,
    repeats,
    eval_git_sha,
    protocol_version,
    engine_version,
    engine_git_sha,
    change_goal,
    language,
    coded_span,
    sessions: dict,
    total_units: int,
) -> dict:
    """One run = one engine x one combo. All units start `pending`."""
    doc = {
        "name": name,
        "description": description,
        "input": input,
        "created_by": created_by,
        "created_at": created_at,
        "status": "queued",
        "cancel_requested": False,
        "cancelled_at": None,
        "launch_id": launch_id,
        "engine": engine,
        "combo": combo,
        "combo_key": combo_key,
        "model_kind": model_kind,
        "route_snapshot": route_snapshot,
        "repeats": repeats,
        "change_goal": change_goal,
        "language": language,
        "coded_span": coded_span,
        "eval_git_sha": eval_git_sha,
        "protocol_version": protocol_version,
        "engine_version": engine_version,
        "engine_git_sha": engine_git_sha,
        "session_count": len(sessions),
        "total_units": total_units,
        "completed_units": 0,
        "done_units": 0,
        "failed_units": 0,
        "cancelled_units": 0,
        "usage": {**ZERO_USAGE, "cost_usd": 0.0},
        "cost_usd_est": 0.0,
        "unpriced_units": 0,
        "tick_seq": 1,
        "last_tick_at": None,
        "cells_wait": {},
        "sessions": sessions,
    }
    return doc
