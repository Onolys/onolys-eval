"""Native sessions pin immutable inputs without creating product-owned records."""

import json
from dataclasses import replace

import pytest
from helpers.native import source

from onolys_eval_backend.eval_sessions import (
    SessionImportError,
    canonical_sha256,
    ensure_session,
    read_transcript,
)

pytestmark = pytest.mark.emulator


def test_same_input_reuses_native_document_and_pinned_transcript(native_services):
    services = native_services
    selected = source(services)
    sid = ensure_session(services, selected)
    assert ensure_session(services, selected) == sid
    saved = services.repository.get_session(sid)
    assert saved.sid == sid and sid == saved.input_sha256[:32]
    assert saved.clinician_speaker == "A"
    raw = json.loads(services.blobs.get_bytes(saved.transcript_ref.path))
    assert canonical_sha256(raw) == saved.transcript_ref.sha256
    assert read_transcript(services.blobs, saved).turns
    assert not list(services.repository.client.collection("sessions").stream())
    assert not list(services.repository.client.collection("users").stream())


def test_changed_input_creates_distinct_session(native_services):
    services = native_services
    selected = source(services)
    sid = ensure_session(services, selected)
    changed = ensure_session(services, replace(selected, change_goal="A changed goal"))
    assert changed != sid
    assert services.repository.get_session(sid).change_goal == selected.change_goal


def test_changed_pinned_transcript_is_rejected(native_services):
    services = native_services
    saved = services.repository.get_session(ensure_session(services, source(services)))
    services.blobs.put_bytes(saved.transcript_ref.path, b'{"turns":[]}', "application/json")
    with pytest.raises(SessionImportError, match="Pinned transcript changed"):
        read_transcript(services.blobs, saved)
