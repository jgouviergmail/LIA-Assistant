"""What another domain removes with a connector is offered to the one unlink (ADR-427).

The port is a kernel: it imports no domain, runs whatever part was offered for a connector
type on the unlink's own session, and hands back what that part will do once the unlink is
committed. A connector no domain keeps anything for costs nothing.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from src.domains.connectors.models import ConnectorType
from src.domains.shared import connector_unlink
from src.domains.shared.connector_unlink import (
    leave_with_connector,
    offer_unlink_part,
    unlink_part_is_offered,
)

pytestmark = pytest.mark.unit

MAILBOX = ConnectorType.GOOGLE_LIA_MAILBOX.value


class _Part:
    """A domain's part: it records what it was run on and hands back what it will do."""

    def __init__(self, afterwards: Callable[[], Awaitable[None]] | None = None) -> None:
        self.ran: list[tuple[object, UUID]] = []
        self.afterwards = afterwards

    async def __call__(self, db: object, user_id: UUID) -> Callable[[], Awaitable[None]] | None:
        self.ran.append((db, user_id))
        return self.afterwards


async def test_a_connector_no_domain_keeps_anything_for_leaves_nothing_to_do() -> None:
    db = AsyncMock()

    assert await leave_with_connector(db, ConnectorType.GOOGLE_GMAIL.value, uuid4()) is None

    assert db.mock_calls == []
    assert not unlink_part_is_offered(ConnectorType.GOOGLE_GMAIL.value)


async def test_an_offered_part_runs_on_the_unlink_s_session_for_its_account() -> None:
    afterwards = AsyncMock()
    part = _Part(afterwards)
    offer_unlink_part(MAILBOX, part)
    db, user_id = AsyncMock(), uuid4()

    handed = await leave_with_connector(db, MAILBOX, user_id)

    assert part.ran == [(db, user_id)]
    # What it will do once the unlink is committed is handed back, not run.
    assert handed is afterwards
    afterwards.assert_not_awaited()
    assert unlink_part_is_offered(MAILBOX)


async def test_a_part_that_has_nothing_left_to_do_hands_back_nothing() -> None:
    part = _Part(None)
    offer_unlink_part(MAILBOX, part)

    assert await leave_with_connector(AsyncMock(), MAILBOX, uuid4()) is None
    assert len(part.ran) == 1


async def test_a_part_is_run_for_its_own_connector_type_only() -> None:
    part = _Part()
    offer_unlink_part(MAILBOX, part)

    assert (
        await leave_with_connector(AsyncMock(), ConnectorType.GOOGLE_GMAIL.value, uuid4()) is None
    )

    assert part.ran == []


async def test_the_type_a_connector_row_carries_finds_its_part() -> None:
    """The unlink passes the row's own enum member, the domain offered its value."""
    part = _Part()
    offer_unlink_part(MAILBOX, part)

    await leave_with_connector(AsyncMock(), ConnectorType.GOOGLE_LIA_MAILBOX, uuid4())

    assert len(part.ran) == 1


async def test_a_part_offered_for_another_type_takes_nobody_s_place() -> None:
    """Several domains may each keep something for a connector of their own."""
    mailbox, gmail = _Part(), _Part()
    offer_unlink_part(MAILBOX, mailbox)
    offer_unlink_part(ConnectorType.GOOGLE_GMAIL.value, gmail)

    await leave_with_connector(AsyncMock(), MAILBOX, uuid4())
    await leave_with_connector(AsyncMock(), ConnectorType.GOOGLE_GMAIL.value, uuid4())

    assert (len(mailbox.ran), len(gmail.ran)) == (1, 1)


async def test_offering_again_replaces_the_part() -> None:
    first, second = _Part(), _Part()
    offer_unlink_part(MAILBOX, first)
    offer_unlink_part(MAILBOX, second)

    await leave_with_connector(AsyncMock(), MAILBOX, uuid4())

    assert (len(first.ran), len(second.ran)) == (0, 1)


def test_an_offer_leaves_the_mapping_it_replaces_untouched() -> None:
    """The seam is replaced, never mutated: what a test saved before is what it restores."""
    before = connector_unlink._parts

    offer_unlink_part(MAILBOX, _Part())

    assert connector_unlink._parts is not before
    assert MAILBOX not in before


def test_the_seam_starts_with_no_part() -> None:
    assert dict(connector_unlink._NOBODY) == {}
