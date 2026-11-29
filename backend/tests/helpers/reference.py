"""Read the immutable historical measurements and verify their original byte hash."""

import gzip
import hashlib
import json
from pathlib import Path


def load_original_tabs():
    root = Path(__file__).resolve().parents[1] / "reference"
    raw = gzip.decompress((root / "original_tabs.json.gz").read_bytes())
    expected = (root / "original_tabs.sha256").read_text().split()[0]
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Historical tab measurements failed their original byte hash")
    return json.loads(raw)
