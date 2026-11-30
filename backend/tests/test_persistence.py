import json
from pathlib import Path

import pytest
from onolys_api.data.blobs import BlobNotFoundError
from onolys_api.data.local_blobs import LocalBlobStore

from onolys_eval_backend.costs import PriceBook, estimate_route_cost
from onolys_eval_backend.storage import read_json, write_json


def test_blob_layout(tmp_path):
    blobs = LocalBlobStore(tmp_path)
    write_json(blobs, 'datasets/reference/s1/transcript.json', {'turns': []})
    blobs.put_bytes('uploads/u/input.txt', b'Client: hi', content_type='text/plain')
    assert read_json(blobs, 'datasets/reference/s1/transcript.json') == {'turns': []}
    assert blobs.list_keys('datasets/') == ['datasets/reference/s1/transcript.json']
    with pytest.raises(BlobNotFoundError):
        read_json(blobs, 'missing')


def test_local_read_range_preserves_short_reads_and_missing_keys(tmp_path):
    blobs = LocalBlobStore(tmp_path)
    data = b"0123456789abcdefghij"
    blobs.put_bytes("audio.wav", data, "audio/wav")
    assert blobs.read_range("audio.wav", 0, 16) == data[:16]
    assert blobs.read_range("audio.wav", 16, 16) == data[16:]
    assert blobs.read_range("audio.wav", len(data) + 1, 16) == b""
    with pytest.raises(BlobNotFoundError):
        blobs.read_range("missing", 0, 16)


def test_repository_roundtrip_and_isolation(native_services):
    repo = native_services.repository
    upload = {'name': 'session.txt', 'kind': 'text', 'paths': {'input': 'uploads/u/input.txt'},
              'has_gold': False, 'created_by': 'user', 'created_at': '2026-11-23T00:00:00Z'}
    repo.create_upload('u', upload)
    assert repo.get_upload('u') == upload
    repo.update_upload('u', {'status': 'ready'})
    assert repo.get_upload('u')['status'] == 'ready'
    run = {'input': {'upload_id': 'u'}, 'created_at': '2026-11-23T00:00:00Z',
           'engine_git_shas': {'miti': 'sha'}, 'engine_versions': {'miti': '1'},
           'status': 'queued', 'usage': {'input_tokens': 10}}
    repo.create_group('r', run)
    repo.create_group('newer', {**run, 'created_at': '2026-11-24T00:00:00Z'})
    assert repo.get_run('r') == run
    assert list(repo.list_runs(limit=1)) == ['newer']
    run['usage']['input_tokens'] = 900
    assert repo.get_run('r')['usage']['input_tokens'] == 10
    with pytest.raises(ValueError):
        repo.create_group('r', {})
    repo.delete_run('r')
    repo.delete_run('r')  # idempotent
    assert repo.get_run('r') is None


def test_cancel_run_sets_flags_once_and_ignores_terminal_runs(native_services):
    repo = native_services.repository
    repo.create_group('done', {'status': 'done'})
    assert repo.cancel_run('done')  # found, but a no-op
    assert 'cancel_requested' not in repo.get_run('done')
    repo.create_group('live', {'status': 'running'})
    assert repo.cancel_run('live', at='T') and repo.cancel_run('live', at='later')
    assert repo.get_run('live')['cancel_requested'] is True
    assert repo.get_run('live')['cancelled_at'] == 'T'  # set once
    assert not repo.cancel_run('absent')


def test_prices_prefer_provider_zero_and_token_fallback(tmp_path):
    path = tmp_path / 'prices.yaml'
    path.write_text('models:\n  provider/model:\n    input_usd_per_million: 2\n'
                    '    output_usd_per_million: 8\n    rate_as_of: "2026-11-23"\n'
                    '    source: "test fixture, not a real provider rate"\n')
    prices = PriceBook.from_yaml(path)
    assert prices.estimate({'input_tokens': 100, 'output_tokens': 20, 'calls': 1, 'cost_usd': 0},
                           'unknown').cost_usd == 0
    exact = prices.estimate({'input_tokens': 1, 'output_tokens': 2, 'cost_usd': 1.23}, 'unknown')
    assert exact.cost_usd == 1.23 and exact.is_estimate is False
    fallback = prices.estimate({'input_tokens': 1000000, 'output_tokens': 500000,
                               'cache_read_tokens': 300000}, 'provider/model')
    assert fallback.cost_usd == 6 and fallback.is_estimate
    assert prices.estimate({'input_tokens': 1, 'output_tokens': 1}, 'unknown').cost_usd is None
    bundled = PriceBook.from_yaml()
    assert bundled.estimate({'input_tokens': 1}, 'gemini/gemini-4-neon').cost_usd is None
    known = bundled.estimate({'input_tokens': 1000000, 'output_tokens': 1000000},
                             'anthropic/claude-sonnet-5-5')
    assert known.cost_usd == 12 and known.is_estimate
    assert 'LiteLLM 1.110.2' in known.source


def test_prices_typesafe_cell_usage_with_bundled_rates():
    cell = {
        "route_snapshot": {"route": {"litellm_id": "typesafe/jev-1.14.0"}},
        "usage": {"input_tokens": 25_000, "output_tokens": 500, "calls": 8, "cost_usd": None},
    }
    estimate = estimate_route_cost(PriceBook.from_yaml(), cell)
    assert estimate.cost_usd == pytest.approx(0.00105)
    assert estimate.is_estimate
    assert estimate.rate_as_of
    assert "LiteLLM" in estimate.source


def test_history_index():
    root = Path(__file__).resolve().parents[2]
    indexes = json.loads((root / 'firestore.indexes.json').read_text())
    assert any(i['collectionGroup'] == 'eval_runs' and i['fieldPath'] == 'created_at'
               and {'order': 'DESCENDING', 'queryScope': 'COLLECTION'} in i['indexes']
               for i in indexes['fieldOverrides'])


def test_gcs_json_and_range_reads():
    from unittest.mock import Mock

    from google.api_core.exceptions import NotFound, RequestRangeNotSatisfiable
    from onolys_api.data.blobs import GcsBlobStore

    sdk = Mock()
    remote = sdk.bucket.return_value
    remote.blob.return_value.download_as_bytes.return_value = b'{"ok":true}'
    blob = Mock()
    blob.name = "datasets/example/manifest.json"
    sdk.list_blobs.return_value = [blob]
    blobs = GcsBlobStore(sdk, "dataset-bucket")
    assert read_json(blobs, "datasets/example/manifest.json") == {"ok": True}
    assert blobs.list_keys("datasets/") == ["datasets/example/manifest.json"]
    write_json(blobs, "uploads/u/transcript.json", {"turns": ["café"]})
    remote.blob.return_value.upload_from_string.assert_called_once_with(
        '{"turns": ["café"]}'.encode(), content_type="application/json",
    )
    with pytest.raises(ValueError):
        write_json(blobs, "uploads/u/invalid.json", {"score": float("nan")})
    download = remote.blob.return_value.download_as_bytes
    data = b"0123456789abcdef"
    download.return_value = data
    assert blobs.read_range("audio.wav", 0, 16) == data
    download.assert_called_with(start=0, end=15)
    download.return_value = b"end"
    assert blobs.read_range("audio.wav", 16, 16) == b"end"
    download.assert_called_with(start=16, end=31)
    download.side_effect = RequestRangeNotSatisfiable("past EOF")
    assert blobs.read_range("audio.wav", 20, 16) == b""
    download.side_effect = NotFound("missing")
    with pytest.raises(BlobNotFoundError):
        blobs.read_range("missing", 0, 16)


def test_named_queue_task_deduplicates_accepted_retry():
    from unittest.mock import MagicMock

    from google.api_core.exceptions import AlreadyExists
    from helpers.app import ENV

    from onolys_eval_backend.config import EvalConfig
    from onolys_eval_backend.queue import TaskQueue

    sdk = MagicMock()
    sdk.create_task.side_effect = AlreadyExists("task already accepted")
    queue = TaskQueue(EvalConfig(**ENV), client=sdk)
    queue.enqueue("transcribe", {"upload_id": "saved"}, task_id="upload-saved")
    task = sdk.create_task.call_args.kwargs["request"]["task"]
    assert task["name"].endswith("/tasks/upload-saved")


@pytest.mark.emulator
def test_firestore_pagination_survives_deleted_cursor(tmp_path):
    import os
    from uuid import uuid4

    from google.cloud import firestore

    from onolys_eval_backend.repository.firestore import FirestoreEvalRepository

    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        pytest.skip("Firestore emulator required")
    client = firestore.Client(project="demo-test")
    repo = FirestoreEvalRepository(client, LocalBlobStore(tmp_path))
    repo.runs = client.collection(f"eval_t13_{uuid4().hex}")
    try:
        upload_id = uuid4().hex
        repo.create_upload(upload_id, {"status": "awaiting_upload"})
        assert repo.transition_upload(upload_id, "awaiting_upload", {"status": "transcribing"})
        assert not repo.transition_upload(upload_id, "awaiting_upload", {"status": "failed"})
        assert repo.get_upload(upload_id)["status"] == "transcribing"
        repo.uploads.document(upload_id).delete()
        for rid in ("a", "b", "c"):
            repo.create_group(rid, {"created_at": "2026-01-01", "status": "running"})
        page, more = repo.list_runs_page(1)
        assert list(page) == ["c"] and more
        repo.runs.document("c").delete()
        page, more = repo.list_runs_page(1, ("2026-01-01", "c"))
        assert list(page) == ["b"] and more
    finally:
        for doc in repo.runs.stream():
            doc.reference.delete()
        client.close()


@pytest.mark.parametrize("model,input_rate,output_rate", [
    ("gpt-6.1-sol", 2, 10), ("gpt-6.1-terra", 1, 5), ("gpt-6-luna", 0.1, 0.5),
])
def test_openai_fallback_rates_have_official_source_and_snapshot(model, input_rate, output_rate):
    prices = PriceBook.from_yaml()
    cost = prices.estimate({"input_tokens": 1000000, "output_tokens": 1000000}, f"openai/{model}")
    assert cost.cost_usd == pytest.approx(input_rate + output_rate)
    assert cost.is_estimate is True and cost.rate_as_of == "2026-11-25"
    assert cost.source.startswith(f"https://developers.openai.com/api/docs/models/{model}")
