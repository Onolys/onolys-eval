"""Bounded process-local projection LRU; only active groups expire with the clock."""
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Any

from cachetools import TLRUCache

from onolys_eval_backend.constants import TERMINAL_RUN_STATES
from onolys_eval_backend.eval_sessions import canonical_sha256

type ProjectionKey = tuple[tuple[str, ...], str]


def projection_key(statuses: Mapping[str, str],
                   cells: Sequence[Mapping[str, Any]]) -> ProjectionKey:
    stamp = sorted((c["combo_key"], c["sid"], c["repeat"], c["attempt"],
                    c.get("run_id") or "", c["status"], c.get("ended") or "")
                   for c in cells)
    return tuple(sorted(statuses)), canonical_sha256([dict(statuses), stamp])


@dataclass
class _Entry:
    value: Any
    terminal: bool


class CompareCache:
    def __init__(self, max_entries: int = 16, ttl: float = 10.0,
                 clock: Callable[[], float] = monotonic):
        if max_entries < 1 or ttl <= 0:
            raise ValueError("Cache size and TTL must be positive")
        self._entries: TLRUCache[ProjectionKey, _Entry] = TLRUCache(
            maxsize=max_entries,
            ttu=lambda _key, entry, now: (
                float("inf") if entry.terminal else now + ttl),
            timer=clock,
        )
        self._lock = RLock()

    def get(self, statuses: Mapping[str, str], cells: Sequence[Mapping[str, Any]]) -> Any:
        key = projection_key(statuses, cells)
        with self._lock:
            entry = self._entries.get(key)
            return None if entry is None else entry.value

    def put(self, statuses: Mapping[str, str], cells: Sequence[Mapping[str, Any]],
            value: Any) -> None:
        key = projection_key(statuses, cells)
        with self._lock:
            # Keep only one generation per selection.
            for old in list(self._entries):
                if old[0] == key[0]:
                    del self._entries[old]
            self._entries[key] = _Entry(value, all(s in TERMINAL_RUN_STATES
                                                   for s in statuses.values()))
