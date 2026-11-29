"""Server-only eval documents using shared ownerless Firestore operations."""

from datetime import UTC, datetime

from google.cloud.firestore import DELETE_FIELD
from onolys_api.data.blobs import unpack
from onolys_api.data.models import Doc
from onolys_api.data.store import (
    Db,
    NotFoundError,
    get_unowned_doc,
    in_transaction,
    query_unowned,
    set_unowned_doc,
    update_unowned_doc,
)
from pydantic import ConfigDict

from onolys_eval_backend import eval_cells
from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES,
    CELLS_COLLECTION,
    REPORT_PREFIX,
    RUNS_COLLECTION,
    SESSIONS_COLLECTION,
    SLOTS_COLLECTION,
    UPLOADS_COLLECTION,
)
from onolys_eval_backend.eval_cells import EvalCell
from onolys_eval_backend.eval_sessions import EvalSession


class _Record(Doc):
    model_config = ConfigDict(extra="allow")


_CANCELLABLE = ACTIVE_RUN_STATES


def _utc_iso():
    return datetime.now(UTC).isoformat()


def _respect_cancel(saved, updates):
    if (saved.get("cancel_requested")
            and updates.get("status") in {"done", "partial", "failed", "cancelled"}):
        human = len(saved.get("sessions", {})) if "human" in saved.get("engines", []) else 0
        status = "partial" if updates.get("done_units", 0) > human else "cancelled"
        return {**updates, "status": status}
    return updates


class FirestoreEvalRepository:
    """Shared ownerless data operations with eval-specific transactional decisions."""

    def __init__(self, client, blobs):
        self.client, self.db = client, Db(client, blobs)
        self.uploads = client.collection(UPLOADS_COLLECTION)
        self.runs = client.collection(RUNS_COLLECTION)
        self.slots = client.collection(SLOTS_COLLECTION)
        self.sessions = client.collection(SESSIONS_COLLECTION)
        self.cells = client.collection(CELLS_COLLECTION)

    def _read(self, ref):
        try:
            return get_unowned_doc(self.db, ref.path, _Record).model_dump(
                mode="json", exclude={"id"}
            )
        except NotFoundError:
            return None

    def create_upload(self, upload_id, data):
        from google.api_core.exceptions import AlreadyExists

        try:
            self.uploads.document(upload_id).create(data)
        except AlreadyExists as exc:
            raise ValueError('Upload already exists') from exc

    def get_upload(self, upload_id):
        return self._read(self.uploads.document(upload_id))

    def update_upload(self, upload_id, updates):
        self._update(self.uploads.document(upload_id), updates)

    def transition_upload(self, upload_id, expected, updates, *, match=None):
        ref = self.uploads.document(upload_id)

        def apply(transaction):
            snapshot = ref.get(transaction=transaction)
            if not snapshot.exists:
                return False
            saved = snapshot.to_dict()
            if (saved['status'] != expected
                    or any(saved.get(key) != value for key, value in (match or {}).items())):
                return False
            transaction.update(ref, updates)
            return True

        return in_transaction(self.db, apply)

    def create_group(self, run_id, data):
        from google.api_core.exceptions import AlreadyExists

        try:
            saved = dict(data)
            if isinstance(saved.get("created_at"), str):
                saved["created_at"] = datetime.fromisoformat(saved["created_at"])
            self.runs.document(run_id).create(saved)
        except AlreadyExists as exc:
            raise ValueError('Run already exists') from exc

    def get_run(self, run_id):
        return self._read(self.runs.document(run_id))

    def delete_run(self, run_id):
        self.runs.document(run_id).delete()

    def list_runs(self, limit=100):
        if limit < 1:
            raise ValueError('limit must be positive')
        page = query_unowned(
            self.db, RUNS_COLLECTION, _Record, order=(("created_at", "DESCENDING"),), limit=limit
        )
        return {doc.id: doc.model_dump(mode="json", exclude={"id"}) for doc in page.items}

    def list_runs_page(self, limit=100, after=None):
        if limit < 1:
            raise ValueError('limit must be positive')
        cursor = None if after is None else {
            "created_at": datetime.fromisoformat(after[0]),
            "__name__": self.runs.document(after[1]),
        }
        page = query_unowned(
            self.db, RUNS_COLLECTION, _Record,
            order=(("created_at", "DESCENDING"), ("__name__", "DESCENDING")),
            limit=limit, cursor=cursor,
        )
        return ({doc.id: doc.model_dump(mode="json", exclude={"id"}) for doc in page.items},
                page.next_cursor is not None)

    def _update(self, ref, updates):
        try:
            update_unowned_doc(self.db, ref.path, updates)
        except NotFoundError as exc:
            raise KeyError(ref.id) from exc

    def update_run(self, run_id, updates):
        self._update(self.runs.document(run_id), updates)

    def cancel_run(self, run_id, at=None):
        ref = self.runs.document(run_id)

        def cancel(transaction):
            snapshot = ref.get(transaction=transaction)
            if not snapshot.exists:
                return False
            run = snapshot.to_dict()
            if run.get('status') in _CANCELLABLE:
                stamp = run.get('cancelled_at') or at or _utc_iso()
                transaction.update(ref, {'cancel_requested': True, 'cancelled_at': stamp})
            return True

        return in_transaction(self.db, cancel)

    def claim_slot(self, provider, run_id, eval_run_id, cap, *, owner=None):
        ref = self.slots.document(provider)

        def claim(transaction):
            if owner:
                run = self.runs.document(eval_run_id).get(transaction=transaction).to_dict() or {}
                if (run.get('tick_owner') != owner or run.get('cancel_requested')
                        or run.get('status') not in _CANCELLABLE):
                    return False
            snapshot = ref.get(transaction=transaction)
            holders = (snapshot.to_dict() or {}).get('holders', {}) if snapshot.exists else {}
            if run_id in holders:
                return True
            if len(holders) >= cap:
                return False
            if snapshot.exists:
                transaction.update(ref, {f'holders.{run_id}': eval_run_id})
            else:
                transaction.set(ref, {'holders': {run_id: eval_run_id}})
            return True

        return in_transaction(self.db, claim)

    def release_slot(self, provider, run_id, *, eval_run_id=None, owner=None):
        ref = self.slots.document(provider)

        def release(transaction):
            if owner:
                run = self.runs.document(eval_run_id).get(transaction=transaction).to_dict() or {}
                if run.get('tick_owner') != owner or run.get('status') not in _CANCELLABLE:
                    return
            snapshot = ref.get(transaction=transaction)
            if snapshot.exists:
                transaction.update(ref, {f'holders.{run_id}': DELETE_FIELD})

        in_transaction(self.db, release)

    def get_slots(self, provider):
        return self._read(self.slots.document(provider)) or {'holders': {}}

    def update_slot(self, provider, fields):
        set_unowned_doc(self.db, self.slots.document(provider).path, fields, merge=True)

    def claim_tick(self, run_id, n, at, owner, until):
        ref = self.runs.document(run_id)

        def claim(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            if run.get('status') not in _CANCELLABLE or run.get('tick_seq') != n:
                return 'noop'
            if run.get('tick_owner') and run.get('tick_lease_until', '') > at:
                return 'busy'
            transaction.update(ref, {
                'tick_seq': n + 1, 'last_tick_at': at,
                'tick_owner': owner, 'tick_lease_until': until,
            })
            return 'claimed'

        return in_transaction(self.db, claim)

    def save_tick(self, run_id, owner, updates):
        ref = self.runs.document(run_id)

        def save(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            if run.get('tick_owner') != owner or run.get('status') not in _CANCELLABLE:
                return False
            transaction.update(ref, _respect_cancel(run, updates))
            return True

        return in_transaction(self.db, save)

    def release_tick(self, run_id, owner):
        ref = self.runs.document(run_id)

        def release(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            if run.get('tick_owner') == owner:
                transaction.update(ref, {'tick_owner': None, 'tick_lease_until': None})

        in_transaction(self.db, release)


    def create_session(self, session: EvalSession) -> None:
        ref = self.sessions.document(session.sid)

        def create(txn):
            snap = ref.get(transaction=txn)
            if snap.exists:
                if snap.get("input_sha256") != session.input_sha256:
                    raise ValueError("Session fingerprint mismatch")
                return
            txn.create(ref, session.to_store())

        in_transaction(self.db, create)

    def get_session(self, sid: str) -> EvalSession | None:
        try:
            return get_unowned_doc(self.db, self.sessions.document(sid).path, EvalSession)
        except NotFoundError:
            return None

    def create_cell(self, cell: EvalCell) -> bool:
        return eval_cells.create_cell(self.db, cell)

    def admit_cell(self, eval_run_id: str, owner: str, cell: EvalCell) -> bool:
        if cell.eval_run_id != eval_run_id:
            raise ValueError("Cell belongs to another eval run")
        return eval_cells.create_cell(self.db, cell, owner=owner)

    def get_cell(self, cell_id: str) -> EvalCell | None:
        try:
            return get_unowned_doc(self.db, self.cells.document(cell_id).path, EvalCell)
        except NotFoundError:
            return None

    def list_cells(self, eval_run_id: str) -> list[EvalCell]:
        return query_unowned(
            self.db, CELLS_COLLECTION, EvalCell, where=(("eval_run_id", "==", eval_run_id),)
        ).items

    def claim_cell(self, cell_id: str, owner: str, now: datetime, until: datetime) -> str:
        return eval_cells.claim_cell(self.db, cell_id, owner, now, until)

    def finish_cell(self, cell_id: str, owner: str, attempt: int, updates: dict, **kwargs) -> bool:
        return eval_cells.finish_cell(self.db, cell_id, owner, attempt, updates, **kwargs)

    def retry_cell(self, cell_id: str, owner: str, attempt: int | None = None) -> bool:
        return eval_cells.retry_cell(self.db, cell_id, owner, attempt)

    def get_report(self, cell_id: str) -> dict | None:
        cell = self.get_cell(cell_id)
        if cell is None:
            return None
        return unpack(self.db.blobs, cell.report_pointer) if cell.report_pointer else cell.report

    def delete_cell(self, cell_id: str) -> None:
        cell = self.get_cell(cell_id)
        if cell and cell.report_pointer:
            self.db.blobs.delete(cell.report_pointer.key)
        self.db.blobs.delete_prefix(f"{REPORT_PREFIX}/{cell_id}/")
        self.cells.document(cell_id).delete()

    def list_active_runs(self, limit: int = 100, cursor: str | None = None):
        return query_unowned(
            self.db, RUNS_COLLECTION, _Record,
            where=(("status", "in", sorted({*ACTIVE_RUN_STATES, "deleting"})),),
            order=(("__name__", "ASCENDING"),), limit=limit, cursor=cursor,
        )
