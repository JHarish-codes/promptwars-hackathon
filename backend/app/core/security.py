"""Simple HMAC-SHA256 token authentication, roles, and IP rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings


class AuthError(Exception):
    """Raised when credentials or tokens are invalid or expired."""


@dataclass(frozen=True)
class AuthenticatedUser:
    username: str
    role: str  # "operator" | "viewer"


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def verify_credentials(username: str, password: str, settings: Settings) -> AuthenticatedUser | None:
    """Verify user credentials in constant time against configured accounts."""
    candidates = [
        (settings.auth_operator_username, settings.auth_operator_password, "operator"),
        (settings.auth_viewer_username, settings.auth_viewer_password, "viewer"),
    ]
    for expected_user, expected_pass, role in candidates:
        user_ok = hmac.compare_digest(username.encode("utf-8"), expected_user.encode("utf-8"))
        pass_ok = hmac.compare_digest(password.encode("utf-8"), expected_pass.encode("utf-8"))
        if user_ok and pass_ok:
            return AuthenticatedUser(username=expected_user, role=role)
    return None


def create_token(
    payload_claims: dict[str, Any],
    settings: Settings,
    ttl_seconds: int,
) -> str:
    """Create a compact HMAC-SHA256 signed token."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        **payload_claims,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(
        settings.resolved_secret_key().encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def create_access_token(user: AuthenticatedUser, settings: Settings) -> str:
    return create_token(
        {"sub": user.username, "role": user.role, "typ": "access"},
        settings=settings,
        ttl_seconds=settings.auth_token_ttl_minutes * 60,
    )


def create_stream_token(
    user: AuthenticatedUser,
    file_id: str,
    kind: str,
    settings: Settings,
    ttl_seconds: int = 600,
) -> str:
    """Create a short-lived, file-scoped token for HTML5 <video> streaming."""
    return create_token(
        {
            "sub": user.username,
            "role": user.role,
            "typ": "stream",
            "file_id": file_id,
            "kind": kind,
        },
        settings=settings,
        ttl_seconds=ttl_seconds,
    )


def decode_and_verify_token(
    token: str,
    settings: Settings,
    expected_type: str = "access",
) -> dict[str, Any]:
    """Verify HMAC signature, expiration, and token type."""
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("Malformed token.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        settings.resolved_secret_key().encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise AuthError("Invalid token encoding.") from exc

    if not hmac.compare_digest(actual_sig, expected_sig):
        raise AuthError("Invalid token signature.")
    if int(payload.get("exp", 0)) < int(time.time()):
        raise AuthError("Token expired.")
    if payload.get("typ") != expected_type:
        raise AuthError("Invalid token scope.")
    return payload


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window IP rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.max_requests <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True
