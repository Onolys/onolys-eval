"""Upload status reads and speaker choice."""

from helpers.app import AUTH, client
from helpers.uploads import upload

from onolys_eval_backend.constants import TRANSCRIBE_DEADLINE_S


def test_missing_upload_and_transcribing_pick(services):
    c = client(services=services)
    assert c.get("/v1/uploads/missing", headers=AUTH).status_code == 404
    uid = upload(c, "x.mp3", b"ID3abc", "audio/mpeg").json()["upload_id"]
    assert (
        c.post(
            f"/v1/uploads/{uid}/speakers", headers=AUTH, json={"clinician_speaker": "T"}
        ).status_code
        == 409
    )


def test_lost_last_poll_is_reconciled_on_read(services, clock):
    c = client(services=services)
    uid = upload(c, "x.mp3", b"ID3abc", "audio/mpeg").json()["upload_id"]
    assert c.get(f"/v1/uploads/{uid}", headers=AUTH).json()["status"] == "transcribing"
    clock.advance(TRANSCRIBE_DEADLINE_S + 1)
    body = c.get(f"/v1/uploads/{uid}", headers=AUTH).json()
    assert body["status"] == "failed" and body["error"]["code"] == "transcription_timeout"
    assert services.repository.get_upload(uid)["status"] == "failed"
