"""Passwords (Argon2id), opaque tokens (only SHA-256 stored), signed values, rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from friday_cloud.config import config

_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def check_password(pw: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        return _ph.verify(stored, pw)
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> tuple[str, str]:
    """(token for the user, hash for the database)."""
    t = secrets.token_urlsafe(32)
    return t, token_hash(t)


def token_hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def sign(value: str) -> str:
    mac = hmac.new(config.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{value}.{mac}"


def unsign(signed: str) -> str | None:
    value, _, mac = signed.rpartition(".")
    good = hmac.new(config.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()[:32]
    return value if value and hmac.compare_digest(mac, good) else None


class RateLimiter:
    """Sliding window per key (IP / email). Per instance: on serverless it is a speed bump,
    not a wall, which is fine next to Argon2's cost."""

    def __init__(self, limit: int, window_s: float) -> None:
        self.limit, self.window = limit, window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


login_limit = RateLimiter(10, 300)    # 10 attempts / 5 min per IP+email
signup_limit = RateLimiter(5, 3600)   # 5 sign-ups / hour per IP
email_limit = RateLimiter(3, 900)     # 3 emails / 15 min per address
