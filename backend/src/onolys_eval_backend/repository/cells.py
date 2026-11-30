"""Session and cell operations of the eval repository."""

from datetime import datetime

from onolys_api.data.blobs import unpack
from onolys_api.data.store import (
    NotFoundError,
    get_unowned_doc,
    in_transaction,
    query_unowned,
)

from onolys_eval_backend import eval_cells
from onolys_eval_backend.constants import (
    REPORT_PREFIX,
)
from onolys_eval_backend.eval_cells import EvalCell
from onolys_eval_backend.eval_sessions import EvalSession


class CellOps:
    """Mixed into the repository; uses its `db`, `sessions` and `cells`."""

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

    def _insert_cell(self, cell: EvalCell) -> bool:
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
            self.db, self.cells.id, EvalCell, where=(("eval_run_id", "==", eval_run_id),)
        ).items

    def claim_cell(self, cell_id: str, owner: str, now: datetime, until: datetime) -> str:
        return eval_cells.claim_cell(self.db, cell_id, owner, now, until)

    def cancel_pending_cell(self, cell_id: str, now: datetime) -> EvalCell | None:
        return eval_cells.cancel_pending_cell(self.db, cell_id, now)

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
