"""A revocation list for tokens, kept on disk."""
from __future__ import annotations

import os


class TokenStore:
    """One empty file for each revoked token id, in one directory."""

    def __init__(self, directory: str) -> None:
        self.directory = directory
        os.makedirs(directory, exist_ok=True)

    def _path(self, jti: str) -> str:
        return os.path.join(self.directory, jti + ".revoked")

    def revoke(self, jti: str) -> None:
        with open(self._path(jti), "w"):
            pass

    def is_revoked(self, jti: str) -> bool:
        return os.path.exists(self._path(jti))
