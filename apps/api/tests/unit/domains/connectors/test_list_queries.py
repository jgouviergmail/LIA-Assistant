"""Authoritative post-command reads remain available when cache invalidation fails."""

import json
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.service import ConnectorService

pytestmark = pytest.mark.unit


async def test_fresh_connector_list_cannot_be_blocked_or_falsified_by_redis() -> None:
    actor_id = uuid4()
    service = ConnectorService(AsyncMock(spec=AsyncSession))
    service.repository.get_all_by_user = AsyncMock(return_value=[])
    with patch(
        "src.infrastructure.cache.redis.get_redis_cache",
        side_effect=AssertionError("An authoritative read consulted the unavailable cache"),
    ):
        result = await service.get_user_connectors(actor_id, fresh=True)
    assert result.connectors == [] and result.total == 0
    service.repository.get_all_by_user.assert_awaited_once_with(actor_id)


async def test_a_cached_list_naming_a_retired_type_is_read_again_from_the_database() -> None:
    """A release that retired a connector type (OpenWeatherMap, 2026-11-20) must not
    fail on the list an earlier release cached: the cache is never the authority."""
    actor_id = uuid4()
    stale = json.dumps(
        {
            "connectors": [
                {
                    "id": str(uuid4()),
                    "user_id": str(actor_id),
                    "connector_type": "openweathermap",
                    "status": "active",
                    "scopes": [],
                    "metadata": {},
                    "created_at": "2026-11-01T00:00:00Z",
                    "updated_at": "2026-11-01T00:00:00Z",
                }
            ],
            "total": 1,
        }
    )
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=stale)
    service = ConnectorService(AsyncMock(spec=AsyncSession))
    service.repository.get_all_by_user = AsyncMock(return_value=[])
    with patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=redis)):
        result = await service.get_user_connectors(actor_id)

    assert result.connectors == [] and result.total == 0
    service.repository.get_all_by_user.assert_awaited_once_with(actor_id)
    key, rewritten = redis.set.await_args.args
    assert key == f"user_connectors:{actor_id}" and "openweathermap" not in rewritten
