"""A Redis played by its semantics, for the mail caches and their claims (ADR-414).

What a mailbox's shared reads need of Redis: ``get``, ``set`` (expiry, NX), the claim's
compare-and-delete script and the generation's ``incr``/``expire``. Shared by the tests of
every client whose message reads are shared across workers.
"""

from __future__ import annotations

from typing import Any

from src.infrastructure.locks.redis_claim import RELEASE_SCRIPT


class FakeRedis:
    """The cache and the claims: get, set (expiry, NX), the claim's two scripts, a counter."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(
        self, key: str, value: str, ex: int | None = None, nx: bool = False
    ) -> bool | None:
        if nx and key in self.store:
            return None
        self.store[key] = value
        return True

    async def eval(self, script: str, numkeys: int, key: str, token: str, *rest: Any) -> int:
        # The Redis EVAL command of the claim's Lua scripts, played by its semantics: no Python
        # eval() anywhere — a script is recognised by identity and never executed.
        owned = self.store.get(key) == token
        if owned and script == RELEASE_SCRIPT:
            del self.store[key]
        return int(owned)

    async def incr(self, key: str) -> int:
        value = int(self.store.get(key) or 0) + 1
        self.store[key] = str(value)
        return value

    async def expire(self, key: str, ttl: int) -> bool:
        return key in self.store
