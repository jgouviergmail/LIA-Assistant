"""The mailbox's door names a grant revoked at its threshold (ADR-399).

The connectors' door freshens the token before any client exists, and RAISES a grant the provider
revoked. Measured 2026-11-25 on the development stack (Google answered ``invalid_grant``): the
analysis' read let it through, the sweep filed a defect with its trace and the read's claim
stayed held. Every opening of the person's mailbox by the analysis goes through ``opening``,
which names that refusal as the door names its others — « your connection expired ».
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from src.core.exceptions import ConnectorAPIError, ConnectorTokenExpiredError
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.source import opening

pytestmark = pytest.mark.unit


async def test_a_grant_revoked_at_the_threshold_is_a_named_refusal() -> None:
    @asynccontextmanager
    async def revoked() -> AsyncIterator[ActiveClient | ClientUnavailable]:
        raise ConnectorTokenExpiredError("The refresh token was revoked.", "google_gmail")
        yield  # pragma: no cover - never reached

    async with opening(revoked()) as opened:
        assert opened is ClientUnavailable.NO_CREDENTIALS


async def test_an_open_mailbox_is_handed_over_and_closed_after_use() -> None:
    closed: list[bool] = []
    client = ActiveClient(
        client=object(), connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
    )

    @asynccontextmanager
    async def door() -> AsyncIterator[ActiveClient | ClientUnavailable]:
        try:
            yield client
        finally:
            closed.append(True)

    async with opening(door()) as opened:
        assert opened is client and closed == []
    assert closed == [True]


async def test_a_refusal_the_door_named_is_kept_as_it_is() -> None:
    @asynccontextmanager
    async def none() -> AsyncIterator[ActiveClient | ClientUnavailable]:
        yield ClientUnavailable.NO_CONNECTOR

    async with opening(none()) as opened:
        assert opened is ClientUnavailable.NO_CONNECTOR


async def test_any_other_failure_of_the_opening_is_the_caller_s_to_classify() -> None:
    @asynccontextmanager
    async def unavailable() -> AsyncIterator[ActiveClient | ClientUnavailable]:
        raise ConnectorAPIError("google_gmail", 503, "unavailable")
        yield  # pragma: no cover - never reached

    with pytest.raises(ConnectorAPIError):
        async with opening(unavailable()):
            pass  # pragma: no cover - never entered


async def test_a_grant_revoked_while_the_mailbox_is_used_is_not_swallowed() -> None:
    # Only the THRESHOLD is named: a failure of the work done inside stays that work's.
    @asynccontextmanager
    async def door() -> AsyncIterator[ActiveClient | ClientUnavailable]:
        yield ClientUnavailable.NO_CLIENT

    with pytest.raises(ConnectorTokenExpiredError):
        async with opening(door()):
            raise ConnectorTokenExpiredError("Revoked mid-read.", "google_gmail")
