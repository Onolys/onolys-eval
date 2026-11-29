"""Read immutable synthetic comparison data; no persistence simulation."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCENARIOS = (
    "counts_golden", "annomi_partial", "lines", "twelve_sessions", "cancelled_partial",
    "provider_skipped", "no_labels_hlqc", "no_labels_phac", "no_completed", "running",
)


def load_scenario(name: str, root: Path | None = None) -> dict:
    return json.loads(((root or HERE) / f"{name}.json").read_text())

