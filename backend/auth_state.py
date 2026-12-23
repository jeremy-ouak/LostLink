"""Short-lived state for the single Uvicorn process used by LostLink locally."""

import secrets
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from threading import Lock
from time import monotonic


@dataclass(frozen=True)
class Signup:
    email: str
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)


@dataclass(frozen=True)
class Session:
    user_id: str
    # Kept server-side for the authenticated API and provider sign-out in US02.
    access_token: str = field(repr=False)


class TemporaryStore[T]:
    """Cookie values are opaque. Only their digests are indexed on the server."""

    def __init__(self, limit: int = 1024):
        self._rows: dict[bytes, tuple[float, T]] = {}
        self._lock = Lock()
        self._limit = limit
        self._busy: set[bytes] = set()

    def put(self, value: T, ttl: int, *, replace: str | None = None) -> str | None:
        with self._lock:
            now = monotonic()
            self._rows = {k: v for k, v in self._rows.items() if v[0] > now}
            old_key = sha256(replace.encode()).digest() if replace else None
            if len(self._rows) >= self._limit and old_key not in self._rows:
                return None
            handle = secrets.token_urlsafe(32)
            if old_key is not None:
                self._rows.pop(old_key, None)
            self._rows[sha256(handle.encode()).digest()] = (now + ttl, value)
            return handle

    def get(self, handle: str | None, *, consume: bool = False) -> T | None:
        if not handle:
            return None
        key = sha256(handle.encode()).digest()
        with self._lock:
            row = self._rows.get(key)
            if row is None:
                return None
            expired = row[0] <= monotonic()
            if consume or expired:
                del self._rows[key]
            return None if expired else row[1]

    @contextmanager
    def claim(self, handle: str):
        """Serialize exchange per pending signup without locking unrelated browsers."""
        key = sha256(handle.encode()).digest()
        with self._lock:
            acquired = key in self._rows and key not in self._busy
            if acquired:
                self._busy.add(key)
        if not acquired:
            yield None
            return
        try:
            yield self.get(handle)
        finally:
            with self._lock:
                self._busy.discard(key)
