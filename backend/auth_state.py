"""Short-lived state for the single Uvicorn process used by LostLink locally."""

import secrets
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

    def put(self, value: T, ttl: int) -> str | None:
        with self._lock:
            now = monotonic()
            self._rows = {k: v for k, v in self._rows.items() if v[0] > now}
            if len(self._rows) >= self._limit:
                return None
            handle = secrets.token_urlsafe(32)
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
