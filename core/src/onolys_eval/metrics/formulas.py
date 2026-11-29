"""Protocol definitions loaded once; evaluating scores performs no I/O."""
from collections.abc import Mapping

from onolys_engine import Engine, evaluate

from ..constants import DEFAULT_EVALUATION

# The engine's protocol is the only source of arithmetic rules.
_SUMMARIES = Engine.load(DEFAULT_EVALUATION).protocol().data["summaries"]
SUMMARY_FORMULAS = tuple((item["id"], item["expr"]) for item in _SUMMARIES)
SUMMARY_REFERENCES = {item["id"]: item["reference"] for item in _SUMMARIES if item.get("reference")}



def compute_summaries(counts: Mapping[str, int | float], globals: Mapping[str, int]
                      ) -> dict[str, float | None]:
    """Evaluate the shared protocol formulas, preserving undefined ratios as null."""
    values = {**counts, **globals}
    return {key: evaluate(expr, values) for key, expr in SUMMARY_FORMULAS}
