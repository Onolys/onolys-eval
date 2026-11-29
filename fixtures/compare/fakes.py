"""Offline scenario-backed EvalRunSource for the compare tests.

Stdlib only, so core and backend tests can both import it. Scenario files are
`fixtures/compare/<name>.json`, produced by `builder.py`.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCENARIOS = (
    "counts_golden", "annomi_partial", "lines", "twelve_sessions", "cancelled_partial",
    "no_labels_hlqc", "no_labels_phac", "no_completed", "running",
)


class SourceNotFound(LookupError):
    """Same name and base as onolys_eval.summary.source.SourceNotFound (stdlib-only copy)."""


def load_scenario(name: str, root: Path | None = None) -> dict:
    return json.loads(((root or HERE) / f"{name}.json").read_text())


class FakeEvalRunSource:
    """Satisfies `onolys_eval.summary.source.EvalRunSource` over one or more scenario dicts.

    `calls` records every read so tests can assert bounded reads and caching."""

    def __init__(self, *scenarios: dict):
        self._by_id = {s["eval_run"]["eval_run_id"]: s for s in scenarios}
        self.calls: list[tuple] = []

    @classmethod
    def from_names(cls, *names: str) -> "FakeEvalRunSource":
        return cls(*(load_scenario(n) for n in names))

    def _scenario(self, eval_run_id: str) -> dict:
        try:
            return self._by_id[eval_run_id]
        except KeyError:
            raise SourceNotFound(eval_run_id) from None

    def _find(self, key: str, getter):
        for scenario in self._by_id.values():
            found = getter(scenario)
            if found is not None:
                return found
        raise SourceNotFound(key)

    def eval_run(self, eval_run_id):
        self.calls.append(("eval_run", eval_run_id))
        return self._scenario(eval_run_id)["eval_run"]

    def cells(self, eval_run_id):
        self.calls.append(("cells", eval_run_id))
        return self._scenario(eval_run_id)["cells"]

    def run_doc(self, sid, run_id):
        self.calls.append(("run_doc", sid, run_id))
        doc = self._find(run_id, lambda s: s["run_docs"].get(run_id))
        if doc["sid"] != sid:
            raise SourceNotFound(run_id)
        return doc

    def report(self, sid, run_id):
        self.calls.append(("report", sid, run_id))
        self.run_doc(sid, run_id)
        return self._find(run_id, lambda s: s["reports"].get(run_id))

    def transcript(self, sid):
        self.calls.append(("transcript", sid))
        return self._find(sid, lambda s: s["transcripts"].get(sid))

    def gold(self, sha256):
        self.calls.append(("gold", sha256))
        return self._find(sha256, lambda s: s["gold"].get(sha256))
