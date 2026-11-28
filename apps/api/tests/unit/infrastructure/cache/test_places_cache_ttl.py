"""A Places cache entry lives as long as its SETTING says (connector settings audit, 2026-11-25).

The three Places caches asked ``get_connector_cache_ttl`` for keys its table did not
hold (``google_places_search``, ``_nearby``, ``_details``) and got the table's silent
300-second fallback: the five minutes the module promises were an accident, and no
operator could change them.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.config import settings
from src.infrastructure.cache.places_cache import PlacesCache

pytestmark = pytest.mark.unit

_DATA = {"places": [{"id": "p1"}]}


def _search(cache: PlacesCache) -> Awaitable[None]:
    return cache.set_search(uuid4(), "bakery", _DATA)


def _nearby(cache: PlacesCache) -> Awaitable[None]:
    return cache.set_nearby(uuid4(), 48.85, 2.35, 500, _DATA)


def _details(cache: PlacesCache) -> Awaitable[None]:
    return cache.set_details(uuid4(), "place-id", _DATA)


@pytest.mark.parametrize("write", [_search, _nearby, _details])
async def test_a_places_entry_lives_as_long_as_its_setting(
    write: Callable[[PlacesCache], Awaitable[None]],
) -> None:
    redis = AsyncMock()

    await write(PlacesCache(redis))

    redis.set.assert_awaited_once()
    assert redis.set.await_args.kwargs["ex"] == settings.places_cache_ttl_seconds


async def test_an_explicit_lifetime_still_wins() -> None:
    redis = AsyncMock()

    await PlacesCache(redis).set_details(uuid4(), "place-id", _DATA, ttl_seconds=42)

    assert redis.set.await_args.kwargs["ex"] == 42
