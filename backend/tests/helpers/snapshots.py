"""Lossless compact JSON through Syrupy's normal filtering and matching hooks."""

import json

from syrupy.extensions.json import JSONSnapshotExtension


class CompactJSONSnapshotExtension(JSONSnapshotExtension):
    def serialize(self, data, **kwargs):
        serialized = super().serialize(data, **kwargs)
        return json.dumps(json.loads(serialized), ensure_ascii=False, separators=(",", ":")) + "\n"
