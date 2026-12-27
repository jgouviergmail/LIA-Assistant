"""A skipped OAuth-health notification must say so (defect 2026-07-30).

The dev instance logged ``oauth_health_check_completed checked=5 healthy=0
error=5 notified=0`` on 35 consecutive runs across three hours. Five connectors
were genuinely broken and nobody was told — and nothing in the logs said why.

Reconstructing the cause required reading the Redis keyspace across four
logical databases and doing arithmetic on a key's remaining TTL to date the one
notification that HAD fired (~12 h earlier, cooldown 12 h). That is an hour of
forensics for a fact one log line owns.

The cooldown is correct behaviour — an ERROR connector must not notify every
five minutes. What was wrong is that the correct behaviour was indistinguishable
from a broken one. ``notified=0`` now always has a companion line naming the
reason, and a counter that separates "suppressed by cooldown" from "user gone".
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.infrastructure.scheduler.oauth_health import (
    _maybe_notify,
    _Reconnection,
    _reconnections,
)


def _reconnection() -> _Reconnection:
    """One service in error, as the job gathers it."""
    connector = Connector(
        id=uuid4(),
        user_id=uuid4(),
        connector_type=ConnectorType.GOOGLE_CALENDAR,
        status=ConnectorStatus.ERROR,
    )
    [reconnection] = _reconnections([connector])
    return reconnection


def _redis(told: _Reconnection | None = None, *, ttl: int = 40000) -> AsyncMock:
    """A Redis holding the cooldown of the reminder ``told``, or none."""
    named = json.dumps([str(row.id) for row in told.connectors]) if told else None
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=named)
    redis.exists = AsyncMock(return_value=0)
    redis.ttl = AsyncMock(return_value=ttl)
    redis.publish = AsyncMock()
    redis.set = AsyncMock()
    return redis


@pytest.mark.asyncio
async def test_cooldown_skip_is_logged_with_its_remaining_time(caplog):
    """The exact silence that cost an hour of forensics."""
    import logging

    told = _reconnection()
    with caplog.at_level(logging.INFO):
        sent = await _maybe_notify(told, redis=_redis(told), db=AsyncMock())

    assert sent is False
    emitted = " ".join(record.getMessage() for record in caplog.records)
    assert "oauth_health_notification_skipped" in emitted
    assert "cooldown" in emitted


@pytest.mark.asyncio
async def test_cooldown_skip_reports_the_seconds_left():
    """Remaining TTL is what dates the last notification — log it, don't infer it."""
    told = _reconnection()
    redis = _redis(told, ttl=1234)

    with patch("src.infrastructure.scheduler.oauth_health.logger") as mock_logger:
        await _maybe_notify(told, redis=redis, db=AsyncMock())

    kwargs = mock_logger.info.call_args.kwargs
    assert kwargs["reason"] == "cooldown"
    assert kwargs["cooldown_remaining_seconds"] == 1234


@pytest.mark.asyncio
async def test_unknown_user_skip_is_logged_with_its_own_reason():
    """The other silent exit: a connector whose user is gone or deactivated."""
    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(return_value=None)

    with (
        patch("src.domains.users.repository.UserRepository", return_value=user_repo),
        patch("src.infrastructure.scheduler.oauth_health.logger") as mock_logger,
    ):
        sent = await _maybe_notify(_reconnection(), redis=_redis(), db=AsyncMock())

    assert sent is False
    assert mock_logger.info.call_args.kwargs["reason"] == "user_unavailable"


@pytest.mark.asyncio
async def test_skips_are_counted_separately_by_reason():
    """A dashboard must distinguish "quiet on purpose" from "quiet by failure"."""
    told = _reconnection()
    with patch(
        "src.infrastructure.observability.metrics_registry.oauth_health_notification_skipped_total"
    ) as counter:
        await _maybe_notify(told, redis=_redis(told), db=AsyncMock())

    counter.labels.assert_called_once_with(reason="cooldown")
    counter.labels.return_value.inc.assert_called_once()
