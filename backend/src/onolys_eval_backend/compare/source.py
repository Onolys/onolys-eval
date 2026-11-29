"""Eval-run read adapter for compare: group, cells, run docs, reports, transcripts, gold."""
import json
import re
from typing import Any

from onolys_api.data.blobs import BlobNotFoundError
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend import eval_view
from onolys_eval_backend.compare.errors import GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.constants import MAX_COMPARE_ATTEMPTS, MAX_UNITS
from onolys_eval_backend.eval_sessions import canonical_sha256
from onolys_eval_backend.scheduler.plan import plan_cells


class ServiceEvalRunSource:
    """Eval-run read adapter; a fresh instance per request keeps its group snapshot isolated."""
    def __init__(
        self, services, max_runs: int = MAX_UNITS, max_attempts: int = MAX_COMPARE_ATTEMPTS
    ):
        self.services = services
        self.max_runs, self.max_attempts = max_runs, max_attempts
        self._groups: dict[str, dict] = {}
        self._cells: dict[str, list[dict]] = {}

    def eval_run(self, eval_run_id: str) -> dict[str, Any]:
        services = self.services
        doc = services.repository.get_run(eval_run_id)
        if not doc:
            raise SourceNotFound(eval_run_id)
        sessions_raw = doc.get("sessions") or {}
        planned = (len(sessions_raw) * len(doc.get("combos") or [])
                   * sum(e != "human" for e in doc.get("engines") or []) * doc["repeats"])
        attempts = sum(len(s.get("runs") or []) for s in sessions_raw.values())
        if planned > self.max_runs or attempts > self.max_attempts:
            raise ReadLimitExceeded(eval_run_id)
        self._groups[eval_run_id] = doc
        self._cells.pop(eval_run_id, None)
        cells = self.cells(eval_run_id)
        sessions = []
        for sid, entry in sorted((doc.get("sessions") or {}).items(),
                                 key=lambda kv: kv[1].get("order", 0)):
            ref = next((c.get("gold_ref") for c in cells if c["sid"] == sid), None)
            sessions.append({"session_id": sid,
                             "dataset_session_id": entry.get("dataset_session_id"),
                             "gold_sha256": ref.get("sha256") if ref else None,
                             "transcript_sha256": entry.get("transcript_sha256")})
        combos = {}
        resolved = (doc.get("saved_config") or {}).get("resolved_combos") or {}
        for cell in plan_cells(doc):
            ck = f"{cell['engine']}|{cell['combo_key']}"
            route = resolved[cell["combo_key"]]["route"]
            model = route.get("litellm_id", "")
            combos[ck] = {**cell["combo"], "combo_key": ck, "engine": cell["engine"],
                          "litellm_id": model, "provider": model.split("/")[0]}
        return {"eval_run_id": eval_run_id, "name": doc.get("name"),
                "dataset_id": (doc.get("input") or {}).get("dataset_id"),
                "status": doc["status"],
                "cancelled_at": doc.get("cancelled_at"), "sessions": sessions,
                "progress": {key: doc.get(key) or 0
                             for key in ("done_units", "total_units")},
                "combos": list(combos.values()), "repeats": doc["repeats"],
                "runs": [{**c, "session_id": c["sid"]} for c in cells]}

    def cells(self, eval_run_id: str) -> list[dict[str, Any]]:
        if eval_run_id not in self._groups:
            self.eval_run(eval_run_id)
        if eval_run_id not in self._cells:
            self._cells[eval_run_id] = [
                {**c, "combo_key": f"{c['engine']}|{c['combo_key']}"} if c.get("engine") else c
                for c in eval_view.list_cells(
                    self.services, eval_run_id, self._groups[eval_run_id])]
        return self._cells[eval_run_id]

    def _session(self, sid):
        session = self.services.repository.get_session(sid)
        if session is None:
            raise SourceNotFound(sid)
        return session

    def run_doc(self, sid: str, run_id: str) -> dict[str, Any]:
        cell = self.services.repository.get_cell(run_id)
        if cell is None or cell.sid != sid or cell.eval_run_id not in self._groups:
            raise SourceNotFound(run_id)
        session = self._session(sid)
        return {
            **cell.model_dump(mode="json"),
            "transcript_sha256": self._groups[cell.eval_run_id]["sessions"][sid][
                "transcript_sha256"],
            "coded_span": session.coded_span.model_dump() if session.coded_span else None,
            "clinician_speaker": session.clinician_speaker,
        }

    def report(self, sid: str, run_id: str) -> dict[str, Any]:
        self.run_doc(sid, run_id)
        report = self.services.repository.get_report(run_id)
        if report is None:
            raise SourceNotFound(run_id)
        return {"report": report}

    def transcript(self, sid: str) -> dict[str, Any]:
        session = self._session(sid)
        try:
            data = json.loads(self.services.blobs.get_bytes(session.transcript_ref.path))
        except BlobNotFoundError as exc:
            raise SourceNotFound(sid) from exc
        return {"sha256": canonical_sha256(data), "transcript": data}

    def gold(self, sha256: str) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise GoldHashMismatch(sha256)
        try:
            return json.loads(self.services.blobs.get_bytes(f"gold/{sha256}.json"))
        except BlobNotFoundError as exc:
            raise SourceNotFound(sha256) from exc
