"""In-memory sliding-window limits (the API runs as a single process)."""

from __future__ import annotations

import time
from collections import deque

from fastapi import Request

_MAX_KEYS = 10_000


def client_ip(request: Request) -> str:
    # Atrás do gateway o peer é sempre o mesmo; o IP de verdade vem no X-Real-IP do nginx.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")


class SlidingWindow:
    def __init__(self, window_seconds: float) -> None:
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def _recent(self, key: str, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        return hits

    def _prune(self, now: float) -> None:
        if len(self._hits) <= _MAX_KEYS:
            return
        for key in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window]:
            del self._hits[key]

    def retry_after(self, key: str, limit: int) -> float | None:
        """Seconds to wait if `key` already reached `limit` in the window, else None."""
        now = time.monotonic()
        hits = self._recent(key, now)
        if len(hits) >= limit:
            return self.window - (now - hits[0])
        if not hits:
            del self._hits[key]
        return None

    def add(self, key: str) -> None:
        now = time.monotonic()
        self._prune(now)
        self._recent(key, now).append(now)

    def hit(self, key: str, limit: int) -> float | None:
        """Counts one hit unless blocked; returns the wait when blocked."""
        wait = self.retry_after(key, limit)
        if wait is None:
            self.add(key)
        return wait

    def clear(self, key: str) -> None:
        self._hits.pop(key, None)
