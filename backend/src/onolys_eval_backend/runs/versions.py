"""Engine identity stored on every run at creation (SP04 swaps only `engine_version`)."""

import json
import re
from importlib import metadata

_DIST = "onolys-engine"
_SHA = re.compile(r"[0-9a-f]{40}")


def engine_identity() -> dict:
    """`engine_version` (int, minor of `0.N.0`) and `engine_git_sha` (40-hex) of the engine.

    No fallback: a missing `vcs_info` or malformed version raises.
    """
    dist = metadata.distribution(_DIST)
    parts = dist.version.split(".")
    if len(parts) != 3 or parts[0] != "0" or not parts[1].isdigit():
        raise RuntimeError(f"{_DIST} version {dist.version!r} is not 0.N.0")
    raw = dist.read_text("direct_url.json")
    if not raw:
        raise RuntimeError(f"{_DIST} has no direct_url.json")
    sha = (json.loads(raw).get("vcs_info") or {}).get("commit_id")
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise RuntimeError(f"{_DIST} direct_url.json has no vcs_info.commit_id")
    return {"engine_version": int(parts[1]), "engine_git_sha": sha}
