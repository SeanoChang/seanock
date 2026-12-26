"""Signed session tokens.

A token is `<payload>.<signature>`. The payload is JSON, the signature is
HMAC-SHA256, and both parts are base64url text without padding.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

MAX_TTL = 24 * 3600


class InvalidToken(Exception):
    """The token is malformed, tampered with, expired or revoked."""


@dataclass(frozen=True)
class Claims:
    sub: str
    exp: int
    scopes: tuple[str, ...]
    jti: str


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(key: bytes, sub: str, exp: int, scopes, jti: str) -> bytes:
    message = sub + str(exp) + ",".join(scopes) + jti
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def issue(key: bytes, sub: str, ttl: int, scopes=[], *, jti: str | None = None, now: int | None = None) -> str:
    """Make a token for `sub` that lasts `ttl` seconds.

    Every token carries the "session" scope, plus the scopes that are given.
    """
    if ttl < 0 or ttl > MAX_TTL:
        raise ValueError("ttl out of range")
    scopes.append("session")
    now = int(time.time()) if now is None else now
    jti = jti or secrets.token_hex(8)
    payload = {"sub": sub, "exp": now + ttl, "scopes": scopes, "jti": jti}
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _b64(body) + "." + _b64(_sign(key, sub, payload["exp"], scopes, jti))


def verify(key: bytes, token: str, *, leeway: int = 0, now: int | None = None, store=None) -> Claims:
    """Check a token and return its claims, or raise InvalidToken."""
    now = int(time.time()) if now is None else now
    try:
        body_text, sig_text = token.split(".")
        data = json.loads(_unb64(body_text))
        claims = Claims(data["sub"], data["exp"], tuple(data["scopes"]), data["jti"])
        signature = _unb64(sig_text)
    except ValueError as err:
        raise InvalidToken("malformed token") from err
    expected = _sign(key, claims.sub, claims.exp, claims.scopes, claims.jti)
    if signature != expected:
        raise InvalidToken("bad signature")
    if now > claims.exp + leeway:
        raise InvalidToken("expired")
    if store is not None and store.is_revoked(claims.jti):
        raise InvalidToken("revoked")
    return claims
