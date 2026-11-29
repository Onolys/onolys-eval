"""Project the common report to the authorable scoring boundary."""
from collections.abc import Mapping
from typing import Any

from .metrics.comparison import Scores


def report_scores(report: Mapping[str, Any]) -> Scores:
    """Project a common report to its authorable counts and global ratings.

    Counts use ``behaviours[].onolys_count.mean`` (possibly fractional across
    runs); globals use the representative ``globals[].onolys.score``. Engine
    summaries, scorecard, evidence and metadata do not enter scoring. Tips are
    authorable but have no numeric metric, so they are also excluded. Metrics
    recompute summaries from these values using the shared protocol formulas.

    Missing fields/items, duplicate IDs, unknown IDs and invalid numeric values
    raise rather than silently defaulting or rounding.
    """
    data = report
    counts = {}
    for entry in data["behaviours"]:
        key = entry["item_id"]
        if key in counts:
            raise ValueError(f"duplicate behaviour item_id: {key}")
        counts[key] = entry["onolys_count"]["mean"]
    globals_ = {}
    for entry in data["globals"]:
        key = entry["item_id"]
        if key in globals_:
            raise ValueError(f"duplicate global item_id: {key}")
        globals_[key] = entry["onolys"]["score"]
    return Scores(counts=counts, globals=globals_)
