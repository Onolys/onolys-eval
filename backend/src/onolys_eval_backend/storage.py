"""Store eval JSON documents as UTF-8 blobs."""

import json

from onolys_api.data.blobs import BlobStore


def read_json(blobs: BlobStore, key: str):
    return json.loads(blobs.get_bytes(key))


def write_json(blobs: BlobStore, key: str, data) -> None:
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    blobs.put_bytes(key, encoded, content_type="application/json")
