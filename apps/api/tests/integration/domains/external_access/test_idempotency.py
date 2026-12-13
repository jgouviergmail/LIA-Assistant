"""One request per Idempotency-Key, on the disposable Redis: replay, mismatch, lease and owner."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from fastapi import status
from redis.asyncio import Redis

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.external_access import errors, idempotency
from src.domains.external_access.idempotency import ClaimKind, bind, claim, payload_digest, release

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _device() -> tuple[object, object]:
    return uuid4(), uuid4()


async def test_a_retry_of_an_admitted_request_observes_it() -> None:
    user, grant = _device()
    digest = payload_digest(text="Quelle météo ?", discussion=None)

    first = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]
    assert first.kind is ClaimKind.NEW and first.owner
    assert await bind(user, grant, "k1", first.owner, "handle-1")  # type: ignore[arg-type]
    again = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]

    assert (again.kind, again.handle) == (ClaimKind.REPLAY, "handle-1")


async def test_a_retry_while_the_first_is_admitted_is_asked_to_wait() -> None:
    user, grant = _device()
    digest = payload_digest(text="Allume la lumière")

    await claim(user, grant, "k1", digest)  # type: ignore[arg-type]
    again = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]

    assert again.kind is ClaimKind.IN_PROGRESS and again.handle is None


async def test_the_same_key_with_another_message_is_refused() -> None:
    user, grant = _device()

    await claim(user, grant, "k1", payload_digest(text="A"))  # type: ignore[arg-type]
    other = await claim(user, grant, "k1", payload_digest(text="B"))  # type: ignore[arg-type]

    assert other.kind is ClaimKind.MISMATCH


async def test_a_key_released_after_a_refusal_is_free_again() -> None:
    user, grant = _device()
    digest = payload_digest(text="A")

    first = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]
    await release(user, grant, "k1", first.owner or "")  # type: ignore[arg-type]
    again = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]

    assert again.kind is ClaimKind.NEW and again.owner != first.owner


async def test_a_dead_claim_expires_with_its_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "external_access_idempotency_lease_seconds", 1)
    user, grant = _device()
    digest = payload_digest(text="A")

    await claim(user, grant, "k1", digest)  # type: ignore[arg-type]
    await asyncio.sleep(1.3)
    again = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]

    assert again.kind is ClaimKind.NEW


async def test_only_the_owner_binds_or_releases() -> None:
    user, grant = _device()
    digest = payload_digest(text="A")
    first = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]

    assert not await bind(user, grant, "k1", "someone-else", "h")  # type: ignore[arg-type]
    await release(user, grant, "k1", "someone-else")  # type: ignore[arg-type]
    held = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]

    assert held.kind is ClaimKind.IN_PROGRESS
    assert await bind(user, grant, "k1", first.owner or "", "h")  # type: ignore[arg-type]


async def test_a_binding_lives_for_the_keys_lifetime() -> None:
    user, grant = _device()
    digest = payload_digest(text="A")
    first = await claim(user, grant, "k1", digest)  # type: ignore[arg-type]
    await bind(user, grant, "k1", first.owner or "", "h")  # type: ignore[arg-type]

    async with Redis.from_url(str(settings.redis_url)) as client:
        keys = [key async for key in client.scan_iter(match=f"*:idem:{user}:{grant}:*")]
        ttl = await client.ttl(keys[0])

    assert len(keys) == 1
    assert settings.external_access_idempotency_lease_seconds < ttl
    assert ttl <= settings.external_access_idempotency_ttl_seconds


async def test_two_devices_of_one_account_keep_their_own_keys() -> None:
    user = uuid4()
    digest = payload_digest(text="A")

    phone = await claim(user, uuid4(), "k1", digest)  # type: ignore[arg-type]
    board = await claim(user, uuid4(), "k1", digest)  # type: ignore[arg-type]

    assert phone.kind is ClaimKind.NEW and board.kind is ClaimKind.NEW


async def test_an_unreadable_store_admits_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    async with Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=1) as dead:

        async def unreachable() -> Redis:
            return dead

        monkeypatch.setattr(idempotency, "get_redis_cache", unreachable)
        with pytest.raises(BaseAPIException) as refused:
            await claim(uuid4(), uuid4(), "k1", payload_digest(text="A"))

    detail = refused.value.detail
    assert isinstance(detail, dict)
    assert (refused.value.status_code, detail["code"]) == (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        errors.ADMISSION_UNAVAILABLE,
    )
    assert refused.value.headers == {"Retry-After": "60"}
