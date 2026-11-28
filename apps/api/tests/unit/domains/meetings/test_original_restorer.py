"""Minutes whose projection lost its original are written again (ADR-395)."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.meetings.original_restorer import restore_minutes_original

pytestmark = pytest.mark.unit

MODULE = "src.domains.meetings.original_restorer"


@pytest.fixture
def harness() -> Iterator[SimpleNamespace]:
    db = AsyncMock()
    db.scalar = AsyncMock(return_value=None)
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=db)
    context.__aexit__ = AsyncMock(return_value=False)
    with (
        patch(f"{MODULE}.get_db_context", return_value=context),
        patch(f"{MODULE}.index_minutes", new_callable=AsyncMock) as index,
    ):
        yield SimpleNamespace(db=db, index=index)


async def test_a_document_no_meeting_points_at_is_left_alone(harness) -> None:
    assert await restore_minutes_original(uuid4()) is False

    harness.index.assert_not_awaited()


async def test_the_minutes_are_written_back_through_their_own_indexing(harness) -> None:
    meeting_id = uuid4()
    harness.db.scalar.return_value = meeting_id
    harness.index.return_value = True

    assert await restore_minutes_original(uuid4()) is True

    harness.index.assert_awaited_once_with(meeting_id)


async def test_an_indexing_that_does_not_complete_is_said(harness) -> None:
    harness.db.scalar.return_value = uuid4()
    harness.index.return_value = False

    assert await restore_minutes_original(uuid4()) is False
