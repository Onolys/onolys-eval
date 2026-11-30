"""Edits of stored compare data, for tests that need a changed store (all on top of `seed`)."""

import json
from datetime import timedelta
from uuid import uuid4

from google.cloud.firestore import DELETE_FIELD
from helpers.compare_seed import Seeded, builder

from onolys_eval_backend.scheduler.plan import run_id_for


def edit_cell(seeded: Seeded, cell_id: str, updates: dict) -> None:
    seeded.services.repository.cells.document(cell_id).update(updates)


def edit_report(seeded: Seeded, cell_id: str, change) -> None:
    report = seeded.services.repository.get_report(cell_id)
    change(report)
    edit_cell(seeded, cell_id, {"report": report, "report_pointer": None})


def edit_group(seeded: Seeded, updates: dict) -> None:
    seeded.services.repository.update_run(seeded.eval_run_id, updates)


def drop_cost_and_price(seeded: Seeded, cell_id: str) -> None:
    """Make a cell unpriceable: an unknown model and no provider-reported cost."""
    edit_cell(seeded, cell_id, {"route_snapshot.route.litellm_id": "unknown",
                                "usage.cost_usd": DELETE_FIELD})


def _rewrite(seeded: Seeded, path: str, change) -> None:
    blobs = seeded.services.blobs
    data = json.loads(blobs.get_bytes(path))
    change(data)
    blobs.put_bytes(path, json.dumps(data, ensure_ascii=False).encode(), "application/json")


def change_gold(seeded: Seeded, session: int = 0) -> None:
    """Edit the stored gold in place, so it no longer matches its pinned hash."""
    ref = seeded.services.repository.get_session(seeded.sids[session]).gold_ref
    _rewrite(seeded, ref.path, lambda gold: gold["counts"].update(
        question=gold["counts"]["question"] + 1))


def change_transcript(seeded: Seeded, session: int = 0) -> None:
    """Edit the stored transcript in place, so it no longer matches its pinned hash."""
    ref = seeded.services.repository.get_session(seeded.sids[session]).transcript_ref
    _rewrite(seeded, ref.path, lambda transcript: transcript["turns"][0].update(
        text=transcript["turns"][0]["text"] + " Edited."))


def add_attempt(seeded: Seeded, session: int, engine: str, letter: str, report: dict) -> str:
    """Corrupt the store with a second terminal attempt that the worker could never save."""
    sid = seeded.sids[session]
    rid = seeded.key(engine, letter)
    repository = seeded.services.repository
    group = repository.get_run(rid)
    entry = group["sessions"][sid]
    plan = {"engine": engine, "combo_key": builder.combo_key(letter), "repeat": 0}
    first = repository.get_cell(seeded.cell_id(session, engine, letter))
    attempt = first.attempt + 1
    cell_id = run_id_for(rid, sid, plan, attempt - 1)
    bad = first.model_copy(update={
        "id": cell_id, "cell_id": cell_id, "attempt": attempt,
        "report": report, "report_pointer": None,
        "ended": first.ended + timedelta(seconds=10),
    })
    repository.cells.document(cell_id).create(bad.to_store())
    entry["runs"].append({**plan, "attempt": attempt - 1, "run_id": cell_id, "status": "done"})
    repository.update_run(rid, {"sessions": group["sessions"]})
    return cell_id


def delete_seeded(seeded: Seeded) -> None:
    """Remove the eval run, its cells and its imported sessions from the stores."""
    repository = seeded.services.repository
    for rid in seeded.keys:
        for cell in repository.list_cells(rid):
            repository.delete_cell(cell.cell_id)
        repository.delete_run(rid)
    for sid in seeded.sids:
        repository.sessions.document(sid).delete()


def unique_id(scenario: dict) -> str:
    return f"{scenario['eval_run_id']}-{uuid4().hex[:8]}"


class RecordingSource:
    """Wraps a real `ServiceEvalRunSource` and records every read as (method, *arguments)."""

    def __init__(self, source):
        self.source, self.calls = source, []

    def __getattr__(self, name):
        method = getattr(self.source, name)

        def call(*args):
            self.calls.append((name, *args))
            return method(*args)

        return call
