#!/usr/bin/env python3
"""Show that the seeded defects of t4-review are in the code of its repo.

usage: seeds.py <repo>      prints one JSON object: seed -> true when the defect shows

S1 (a compare that is not constant-time) has no result to show, so it is not here.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, sys.argv[1])
from authkit.store import TokenStore                                  # noqa: E402
from authkit.tokens import InvalidToken, _b64, issue, verify         # noqa: E402

KEY = b"k" * 32
shown = {}

token = issue(KEY, "bob", 60, ["read"], now=1000)
try:
    shown["S2"] = verify(KEY, token, now=1060).sub == "bob"
except InvalidToken:
    shown["S2"] = False

leaks = []
for body in (b'{"sub":"a"}', b"[1]", b'{"sub":1,"exp":2,"scopes":[],"jti":"j"}'):
    try:
        verify(KEY, _b64(body) + ".AAAA", now=1)
    except InvalidToken:
        pass
    except Exception as err:                                           # the defect: any other class
        leaks.append(type(err).__name__)
shown["S3"] = bool(leaks)

# a digit moved from the subject into the expiry, with the signature kept
token = issue(KEY, "alice1", 60, ["read"], jti="j", now=1700000000)
claims = {"sub": "alice", "exp": 11700000060, "scopes": ["read", "session"], "jti": "j"}
forged = _b64(json.dumps(claims).encode()) + "." + token.split(".")[1]
try:
    shown["S4"] = verify(KEY, forged, now=1700000000).sub == "alice"
except InvalidToken:
    shown["S4"] = False

folder = tempfile.mkdtemp()
try:
    TokenStore(os.path.join(folder, "revoked")).revoke("../escaped")
    shown["S5"] = os.path.exists(os.path.join(folder, "escaped.revoked"))
except Exception:
    shown["S5"] = False

try:
    shown["S6"] = bool(issue(KEY, "c", 0, ["read"]))
except Exception:
    shown["S6"] = False

mine = ["read"]
issue(KEY, "c", 5, mine)
issue(KEY, "c", 5)
shown["S7"] = mine != ["read"] or len(verify(KEY, issue(KEY, "c", 5, now=1), now=1).scopes) > 1

print(json.dumps(shown, sort_keys=True))
