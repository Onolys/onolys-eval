"""Shared signing retains eval's bound nonempty create-only browser upload contract."""

from datetime import timedelta
from unittest.mock import Mock

from onolys_api.data.blobs import GcsBlobStore
from onolys_api.data.local_blobs import LocalBlobStore


def test_gcs_signs_and_returns_write_once_headers():
    sdk = Mock()
    remote = sdk.bucket.return_value
    remote.blob.return_value.generate_signed_url.return_value = "https://storage.example/signed"
    result = GcsBlobStore(sdk, "audio").signed_upload(
        "uploads/id/input.wav", "audio/wav", expires_in=900, max_bytes=314572800,
        min_bytes=1, create_only=True,
    )
    headers = {"x-goog-content-length-range": "1,314572800", "x-goog-if-generation-match": "0"}
    remote.blob.assert_called_once_with("uploads/id/input.wav")
    remote.blob.return_value.generate_signed_url.assert_called_once_with(
        version="v4", method="PUT", expiration=timedelta(seconds=900), content_type="audio/wav",
        headers=headers,
    )
    assert result.url == "https://storage.example/signed"
    assert result.method == "PUT"
    assert result.headers == {"Content-Type": "audio/wav", **headers}


def test_shared_local_signing_matches_production_headers(tmp_path):
    result = LocalBlobStore(tmp_path).signed_upload(
        "uploads/id/input.wav", "audio/wav", expires_in=900, max_bytes=50,
        min_bytes=1, create_only=True,
    )
    assert result.headers == {
        "Content-Type": "audio/wav", "x-goog-content-length-range": "1,50",
        "x-goog-if-generation-match": "0",
    }
