"""Engine identity stored on every run at creation."""

import json
import re
from importlib import metadata

import onolys_engine

_DIST = "onolys-engine"
_SHA = re.compile(r"[0-9a-f]{40}")


def engine_identity() -> dict:
    """Return the installed engine's public version and source commit."""
    dist = metadata.distribution(_DIST)
    raw = dist.read_text("direct_url.json")
    if not raw:
        raise RuntimeError(f"{_DIST} has no direct_url.json")
    sha = (json.loads(raw).get("vcs_info") or {}).get("commit_id")
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise RuntimeError(f"{_DIST} direct_url.json has no vcs_info.commit_id")
    return {"engine_version": onolys_engine.engine_version(), "engine_git_sha": sha}
