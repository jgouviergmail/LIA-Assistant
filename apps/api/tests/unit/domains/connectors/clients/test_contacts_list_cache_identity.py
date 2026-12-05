"""A cached contacts listing answers only the request it was read for.

The first page of ``list_connections`` was cached under the account alone: a
page read with the listing's few fields, or ten contacts, answered a later
request for every field, or fifty — fewer fields or fewer people than asked,
said nowhere. The key now names the whole request (the person fields sent and
the page size), and an invalidation still reaches every variant.
"""

from __future__ import annotations

import fnmatch
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.domains.connectors.clients.google_people_client import GooglePeopleClient
from src.domains.connectors.schemas import ConnectorCredentials
from src.infrastructure.cache.contacts_cache import ContactsCache

pytestmark = pytest.mark.unit


def _redis() -> MagicMock:
    """Replace the Redis transport, keeping the real cache's keys and envelopes."""
    entries: dict[str, str] = {}

    async def get(key: str) -> str | None:
        return entries.get(key)

    async def put(key: str, value: str, *, ex: int) -> None:
        assert ex > 0
        entries[key] = value

    async def delete(*keys: str) -> int:
        removed = sum(key in entries for key in keys)
        for key in keys:
            entries.pop(key, None)
        return removed

    async def scan(cursor: int, *, match: str, count: int) -> tuple[int, list[str]]:
        return 0, [key for key in entries if fnmatch.fnmatchcase(key, match)]

    return MagicMock(
        get=AsyncMock(side_effect=get),
        set=AsyncMock(side_effect=put),
        delete=AsyncMock(side_effect=delete),
        scan=AsyncMock(side_effect=scan),
    )


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> Iterator[MagicMock]:
    fake = _redis()
    monkeypatch.setattr(
        "src.domains.connectors.clients.cache_mixin.get_redis_cache", AsyncMock(return_value=fake)
    )
    yield fake


def _client() -> tuple[GooglePeopleClient, AsyncMock]:
    client = GooglePeopleClient(
        uuid4(), ConnectorCredentials(access_token="unused", account_binding="grant-a"), MagicMock()
    )

    async def answer(*_: object, **kwargs: Any) -> dict[str, Any]:
        params = kwargs["params"]
        people = [
            {"resourceName": f"people/c{index}", "read": params["personFields"]}
            for index in range(params["pageSize"])
        ]
        return {"connections": people, "totalItems": len(people)}

    request = AsyncMock(side_effect=answer)
    client._make_request = request
    return client, request


@pytest.mark.usefixtures("redis")
async def test_a_page_read_with_some_fields_never_answers_a_request_for_others() -> None:
    client, request = _client()
    try:
        await client.list_connections(page_size=10, fields=["names"])

        wide = await client.list_connections(page_size=10, fields=["names", "phoneNumbers"])

        assert wide["from_cache"] is False
        assert wide["connections"][0]["read"] == "names,phoneNumbers"
        assert request.await_count == 2
    finally:
        await client.close()


@pytest.mark.usefixtures("redis")
async def test_a_smaller_page_never_answers_a_bigger_one() -> None:
    client, request = _client()
    try:
        await client.list_connections(page_size=5)

        bigger = await client.list_connections(page_size=20)

        assert bigger["from_cache"] is False
        assert len(bigger["connections"]) == 20
        assert request.await_count == 2
    finally:
        await client.close()


@pytest.mark.usefixtures("redis")
async def test_the_same_request_is_still_served_from_the_cache() -> None:
    client, request = _client()
    try:
        await client.list_connections(page_size=10, fields=["names", "emailAddresses"])

        again = await client.list_connections(page_size=10, fields=["emailAddresses", "names"])

        # The field ORDER is no part of the request's identity.
        assert again["from_cache"] is True
        assert request.await_count == 1
    finally:
        await client.close()


async def test_an_invalidation_reaches_every_variant_of_the_listing() -> None:
    redis = _redis()
    cache = ContactsCache(redis).for_source("a" * 64)
    user = uuid4()
    await cache.set_list(user, {"page": "narrow"}, request="names|10")
    await cache.set_list(user, {"page": "wide"}, request="names,phoneNumbers|50")

    await ContactsCache(redis).invalidate_user(user)

    assert (await cache.get_list(user, request="names|10"))[0] is None
    assert (await cache.get_list(user, request="names,phoneNumbers|50"))[0] is None
