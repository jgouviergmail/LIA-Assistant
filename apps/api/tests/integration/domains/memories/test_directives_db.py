"""The directives a person dictated, read on real PostgreSQL (ADR-415).

The read that feeds every turn is one statement: the live directives of ONE account,
oldest first, beside their exact count and total size computed over the whole set
before the page is cut. The pin's one door refuses to unpin a directive, on the wire.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.memories.models import Memory
from src.domains.memories.protection import FACT_CATEGORIES
from src.domains.memories.repository import MemoryRepository
from src.domains.memories.router import router
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_FIRST = datetime(2026, 1, 1, tzinfo=UTC)


async def _user(async_session: AsyncSession) -> User:
    user = User(
        email=f"directives-{uuid4().hex[:6]}@example.com",
        hashed_password="x",
        is_active=True,
        is_superuser=False,
        full_name="Directive Owner",
    )
    async_session.add(user)
    await async_session.flush()
    return user


def _memory(owner: User, content: str, category: str, day: int, **fields: object) -> Memory:
    return Memory(
        user_id=owner.id,
        content=content,
        category=category,
        created_at=_FIRST + timedelta(days=day),
        **fields,
    )


@pytest.fixture
async def owner(async_session: AsyncSession) -> User:
    user = await _user(async_session)
    other = await _user(async_session)
    async_session.add_all(
        [
            _memory(user, "Speak to me informally", "procedural", 2),
            _memory(user, "Answer in short sentences", "procedural", 1),
            _memory(user, "A revoked rule", "procedural", 0, invalidated_at=_FIRST),
            _memory(user, "Drinks green tea", "preference", 3),
            _memory(other, "Another account's rule", "procedural", 0),
        ]
    )
    await async_session.commit()
    return user


class TestReadingDirectives:
    async def test_the_live_directives_of_one_account_oldest_first_with_exact_aggregates(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        rows, count, total_chars = await MemoryRepository(async_session).read_directives(
            owner.id, limit=10
        )

        assert [row.content for row in rows] == [
            "Answer in short sentences",
            "Speak to me informally",
        ]
        assert count == 2
        assert total_chars == len("Answer in short sentences") + len("Speak to me informally")

    async def test_the_aggregates_cover_the_whole_set_when_the_page_is_cut(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        rows, count, total_chars = await MemoryRepository(async_session).read_directives(
            owner.id, limit=1
        )

        assert [row.content for row in rows] == ["Answer in short sentences"]
        assert count == 2
        assert total_chars == len("Answer in short sentences") + len("Speak to me informally")

    async def test_an_account_without_directive_reads_nothing(
        self, async_session: AsyncSession
    ) -> None:
        nobody = await _user(async_session)
        await async_session.commit()

        assert await MemoryRepository(async_session).read_directives(nobody.id, limit=10) == (
            [],
            0,
            0,
        )

    async def test_the_recency_fallback_can_serve_facts_alone(
        self, async_session: AsyncSession, owner: User
    ) -> None:
        recent = await MemoryRepository(async_session).get_recent_for_user(
            owner.id, limit=10, categories=FACT_CATEGORIES, with_vectors=False
        )

        assert [row.content for row in recent] == ["Drinks green tea"]


class TestThePinRoute:
    @pytest.mark.parametrize(("category", "status"), [("procedural", 409), ("personal", 200)])
    async def test_unpinning_a_directive_is_refused_on_the_wire(
        self, async_session: AsyncSession, test_user: User, category: str, status: int
    ) -> None:
        row = Memory(user_id=test_user.id, content="A held memory", category=category, pinned=True)
        async_session.add(row)
        await async_session.commit()
        identity = row.id
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_db] = lambda: async_session
        app.dependency_overrides[get_current_active_session] = lambda: test_user
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.patch(f"/memories/{identity}/pin", json={"pinned": False})

        assert response.status_code == status
        if status == 409:
            assert response.json()["detail"]["error_code"] == "DIRECTIVE_ALWAYS_PINNED"
        current = await async_session.scalar(
            select(Memory.pinned)
            .where(Memory.id == identity)
            .execution_options(populate_existing=True)
        )
        assert current is (status == 409)
