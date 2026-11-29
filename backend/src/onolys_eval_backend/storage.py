"""Eval JSON and upload operations over the shared blob-store implementation."""

import json

from onolys_api.data.blobs import BlobNotFoundError, BlobStore, GcsBlobStore


class Bucket:
    def __init__(self, blobs: BlobStore):
        self.blobs = blobs

    def read_bytes(self, path):
        try:
            return self.blobs.get_bytes(path)
        except BlobNotFoundError as error:
            raise FileNotFoundError(path) from error

    def write_bytes(self, path, data, *, content_type):
        self.blobs.put_bytes(path, data, content_type)

    def read_json(self, path):
        return json.loads(self.read_bytes(path))

    def write_json(self, path, data):
        self.write_bytes(
            path, json.dumps(data, ensure_ascii=False, allow_nan=False).encode(),
            content_type="application/json",
        )

    def list(self, prefix):
        return sorted(self.blobs.list_keys(prefix))

    def delete(self, path):
        self.blobs.delete(path)

    def size(self, path):
        return self.blobs.size(path)

    def read_head(self, path, n):
        if isinstance(self.blobs, GcsBlobStore):
            from google.api_core.exceptions import NotFound

            try:
                return (self.blobs.client.bucket(self.blobs.bucket).blob(path)
                        .download_as_bytes(start=0, end=n - 1))
            except NotFound as error:
                raise FileNotFoundError(path) from error
        return self.read_bytes(path)[:n]

    def signed_upload_url(self, path, content_type, *, expires_s, max_bytes):
        upload = self.blobs.signed_upload(
            path, content_type, max_bytes=max_bytes, expires_in=expires_s,
            min_bytes=1, create_only=True,
        )
        return {"url": upload.url, "method": upload.method, "headers": upload.headers}
