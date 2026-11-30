import json
import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

import onolys_engine
import pytest

from onolys_eval_backend.runs import versions
from onolys_eval_backend.runs.versions import engine_identity


def _dist(direct_url):
    return SimpleNamespace(
        version="0.1.0",
        read_text=lambda name: direct_url if name == "direct_url.json" else None,
    )


def test_engine_identity_real_install():
    pyproject = Path(__file__).resolve().parents[3] / "pyproject.toml"
    pin = tomllib.loads(pyproject.read_text())["tool"]["uv"]["sources"]["onolys-engine"]["rev"]
    ident = engine_identity()

    assert isinstance(ident["engine_version"], int)
    assert ident["engine_version"] == onolys_engine.engine_version()
    assert re.fullmatch(r"[0-9a-f]{40}", ident["engine_git_sha"])
    assert ident["engine_git_sha"] == pin


def test_engine_identity_uses_public_version_accessor(monkeypatch):
    raw = json.dumps({"vcs_info": {"vcs": "git", "commit_id": "b" * 40}})
    monkeypatch.setattr(versions.metadata, "distribution", lambda _name: _dist(raw))
    monkeypatch.setattr(onolys_engine, "engine_version", lambda: 7)

    assert engine_identity() == {"engine_version": 7, "engine_git_sha": "b" * 40}


@pytest.mark.parametrize("raw", [json.dumps({"url": "file:///x"}), None, json.dumps({"vcs_info": {}})])
def test_engine_identity_raises_without_vcs_info(monkeypatch, raw):
    monkeypatch.setattr(versions.metadata, "distribution", lambda _name: _dist(raw))
    with pytest.raises(RuntimeError):
        engine_identity()
