"""Upload fixtures: native services with a fake STT adapter, and a controllable clock."""

import pytest
from helpers.uploads import Stt
from onolys_api.transcription import SttParams


@pytest.fixture
def services(native_services):
    services = native_services
    services.stt = Stt()
    services.stt_factory = lambda provider: services.stt
    services.stt_params = lambda language: SttParams(provider="fake", model="synthetic", language=language)
    services.enqueued = []
    enqueue = services.queue.enqueue

    def record(kind, payload, *, delay_seconds=0, task_id=None):
        before = len(services.queue.transport.pending)
        enqueue(kind, payload, delay_seconds=delay_seconds, task_id=task_id)
        if len(services.queue.transport.pending) > before:
            services.enqueued.append((kind, dict(payload), delay_seconds))

    services.queue.enqueue = record
    return services


class FakeClock:
    def __init__(self):
        from datetime import UTC, datetime

        self.value = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self):
        return self.value

    def advance(self, seconds):
        from datetime import timedelta

        self.value += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch):
    from onolys_eval_backend.uploads import audio, direct, status, transcribe

    fake = FakeClock()
    for module in (audio, direct, status, transcribe):
        monkeypatch.setattr(module, "utc_now", fake)
    return fake
