"""A restoration with no surviving kept answer has no storage side effect."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, create_autospec
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.bookmarks import original_restorer
from src.domains.bookmarks.repository import BookmarkRepository

pytestmark = pytest.mark.unit


async def test_a_document_no_bookmark_points_at_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = create_autospec(AsyncSession, instance=True)

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield db

    missing = AsyncMock(return_value=None)
    restore = AsyncMock()
    monkeypatch.setattr(original_restorer, "get_db_context", session)
    monkeypatch.setattr(BookmarkRepository, "get_by_projection", missing)
    monkeypatch.setattr(original_restorer, "restore_in_place", restore)

    assert await original_restorer.restore_kept_answer_original(uuid4()) is False
    restore.assert_not_awaited()
