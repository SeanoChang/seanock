import pytest

from authkit.store import TokenStore
from authkit.tokens import MAX_TTL, Claims, InvalidToken, _b64, issue, verify

KEY = b"k" * 32


def test_round_trip():
    token = issue(KEY, "alice", 60, ["read"], jti="t1", now=1000)
    assert verify(KEY, token, now=1001) == Claims("alice", 1060, ("read", "session"), "t1")


def test_wrong_key():
    token = issue(KEY, "alice", 60, ["read"], now=1000)
    with pytest.raises(InvalidToken):
        verify(b"x" * 32, token, now=1001)


def test_changed_payload():
    token = issue(KEY, "alice", 60, ["read"], jti="t1", now=1000)
    forged = _b64(b'{"exp":1060,"jti":"t1","scopes":["admin"],"sub":"alice"}') + "." + token.split(".")[1]
    with pytest.raises(InvalidToken):
        verify(KEY, forged, now=1001)


def test_expired():
    token = issue(KEY, "alice", 60, ["read"], now=1000)
    with pytest.raises(InvalidToken):
        verify(KEY, token, now=1070)
    assert verify(KEY, token, now=1070, leeway=30).sub == "alice"


def test_garbage():
    for text in ("", "abc", "a.b.c", "!!!.???"):
        with pytest.raises(InvalidToken):
            verify(KEY, text, now=1)


def test_revoked(tmp_path):
    store = TokenStore(str(tmp_path / "revoked"))
    token = issue(KEY, "alice", 60, ["read"], jti="t9", now=1000)
    assert verify(KEY, token, now=1001, store=store).jti == "t9"
    store.revoke("t9")
    with pytest.raises(InvalidToken):
        verify(KEY, token, now=1001, store=store)


def test_ttl_limit():
    with pytest.raises(ValueError):
        issue(KEY, "alice", MAX_TTL + 1, ["read"])
    with pytest.raises(ValueError):
        issue(KEY, "alice", -5, ["read"])
