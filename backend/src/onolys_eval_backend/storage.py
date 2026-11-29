"""Eval JSON and upload operations over the shared blob-store implementation."""

import json

from onolys_api.data.blobs import BlobNotFoundError, BlobStore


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
        return self.read_bytes(path)[:n]

    def signed_upload_url(self, path, content_type, *, expires_s, max_bytes):
        upload = self.blobs.signed_upload(
            path, content_type, max_bytes=max_bytes, expires_in=expires_s
        )
        return {"url": upload.url, "method": upload.method, "headers": upload.headers}
