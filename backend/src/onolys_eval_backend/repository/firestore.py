"""The Firestore eval repository: uploads, run groups, cancellation."""

from datetime import UTC, datetime

from onolys_api.data.models import Doc
from onolys_api.data.store import (
    Db,
    NotFoundError,
    get_unowned_doc,
    in_transaction,
    query_unowned,
    update_unowned_doc,
)
from pydantic import ConfigDict

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES,
    CELLS_COLLECTION,
    RUNS_COLLECTION,
    SESSIONS_COLLECTION,
    SLOTS_COLLECTION,
    UPLOADS_COLLECTION,
)
from onolys_eval_backend.repository.cells import CellOps
from onolys_eval_backend.repository.leases import LeaseOps


class _Record(Doc):
    model_config = ConfigDict(extra="allow")


def _utc_iso():
    return datetime.now(UTC).isoformat()


class FirestoreEvalRepository(LeaseOps, CellOps):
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
            self.db, self.runs.id, _Record, order=(("created_at", "DESCENDING"),), limit=limit
        )
        return {doc.id: doc.model_dump(mode="json", exclude={"id"}) for doc in page.items}

    def find_duplicate_runs(self, dedupe_key: str) -> list[dict]:
        fields = ("combo_key", "engine", "status", "created_at", "engine_version")
        page = query_unowned(
            self.db, self.runs.id, _Record,
            where=(
                ("dedupe_key", "==", dedupe_key),
                ("status", "in", sorted({*ACTIVE_RUN_STATES, "done"})),
            ),
            projection=fields,
        )
        return [
            {"run_id": doc.id, **doc.model_dump(mode="json", include=set(fields))}
            for doc in page.items
        ]

    def list_runs_page(self, limit=100, after=None):
        if limit < 1:
            raise ValueError('limit must be positive')
        cursor = None if after is None else {
            "created_at": datetime.fromisoformat(after[0]),
            "__name__": self.runs.document(after[1]),
        }
        page = query_unowned(
            self.db, self.runs.id, _Record,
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
            if run.get('status') in ACTIVE_RUN_STATES:
                stamp = run.get('cancelled_at') or at or _utc_iso()
                transaction.update(ref, {'cancel_requested': True, 'cancelled_at': stamp})
            return True

        return in_transaction(self.db, cancel)


    def list_active_runs(self, limit: int = 100, cursor: str | None = None):
        return query_unowned(
            self.db, self.runs.id, _Record,
            where=(("status", "in", sorted({*ACTIVE_RUN_STATES, "deleting"})),),
            order=(("__name__", "ASCENDING"),), limit=limit, cursor=cursor,
        )
