"""Lossless compact JSON through Syrupy's normal filtering and matching hooks."""

import json

from syrupy.extensions.json import JSONSnapshotExtension
from syrupy.filters import props
from syrupy.matchers import path_type

FLOAT_PLACES = 9
ignore_elapsed_s = props("elapsed_s")
round_floats = path_type(types=(float,), replacer=lambda data, _: round(data, FLOAT_PLACES))


class CompactJSONSnapshotExtension(JSONSnapshotExtension):
    def serialize(self, data, **kwargs):
        serialized = super().serialize(data, **kwargs)
        return json.dumps(json.loads(serialized), ensure_ascii=False, separators=(",", ":")) + "\n"
