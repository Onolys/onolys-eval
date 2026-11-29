"""Upload builders and the fake STT adapter shared by the upload and run tests."""

import json

from helpers.app import AUTH
from onolys_api.transcription import SttCompletion, SttRun
from onolys_engine import Transcript

from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.queue import TaskQueue


def transcript(roles=True):
    return {
        "turns": [
            {
                "id": "t1",
                "speaker": "T",
                "role": "clinician" if roles else None,
                "text": "actual speech " * 30,
            },
            {
                "id": "t2",
                "speaker": "C",
                "role": "client" if roles else None,
                "text": "client speech " * 10,
            },
        ]
    }


def local_queue():
    from helpers.app import ENV

    return TaskQueue(EvalConfig(**{**ENV, "ENV": "test", "AUDIO_BUCKET": ""}))


class Stt:
    def __init__(self):
        self.starts = []
        self.polls = []
        self.complete = False

    async def start(self, audio, params):
        self.starts.append((audio, params))
        return "opaque-handle"

    async def poll(self, handle):
        self.polls.append(handle)
        if not self.complete:
            return None
        return SttCompletion(
            transcript=Transcript.model_validate(transcript(False)),
            run=SttRun(
                provider="fake", model="synthetic", language_requested="en", adapter_version="test"
            ),
        )


def upload(c, name="session.json", raw=None, mime="application/json", **kwargs):
    return c.post(
        "/v1/uploads",
        headers=AUTH,
        files={"file": (name, json.dumps(transcript()).encode() if raw is None else raw, mime)},
        **kwargs,
    )


def gold():
    from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
    from onolys_eval.metrics.formulas import compute_summaries

    counts, globals_ = dict.fromkeys(COUNT_IDS, 0), dict.fromkeys(GLOBAL_IDS, 3)
    return {
        "schema": "gold.v1",
        "dataset_id": "synthetic",
        "session_id": "one",
        "source": {
            "coded_url": "https://example.org/coded",
            "uncoded_url": "https://example.org/raw",
            "retrieved_at": "2026-11-23T00:00:00+00:00",
            "sha256": "a" * 64,
        },
        "coded_span": {"start_turn": 0, "end_turn": 2},
        "counts": counts,
        "globals": globals_,
        "summaries": compute_summaries(counts, globals_),
        "utterance_codes": [{"turn_id": "t1", "codes": []}],
        "parse": {"method": "auto", "warnings": []},
    }


def start_direct(c, **body):
    payload = {"filename": "talk.wav", "content_type": "audio/wav", "size": 5000, **body}
    return c.post("/v1/uploads/audio", headers=AUTH, json=payload)
