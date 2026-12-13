"""The memory screen's list states exact counts, whatever page it carries (ADR-185).

The screen shows its memories in parts — the directives, the facts that last, the facts
that pass — each with its count. A count shown is a claim: it is an aggregate over the
account's whole set, never the size of the page read, and a page shorter than the set
says so by carrying the exact total beside it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MEMORY_LIST_MAX_ITEMS
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.memories.models import Memory, MemoryCategory
from src.domains.memories.router import router
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@asynccontextmanager
async def _client(async_session: AsyncSession, user: User) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: async_session
    app.dependency_overrides[get_current_active_session] = lambda: user
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


def _memory(
    owner: User, content: str, *, minutes: int, category: str = "event", pinned: bool = False
) -> Memory:
    return Memory(
        user_id=owner.id,
        content=content,
        category=category,
        pinned=pinned,
        created_at=_NOW - timedelta(minutes=minutes),
    )


async def test_the_counts_are_the_account_s_whole_set_not_the_page_read(
    async_session: AsyncSession, test_user: User
) -> None:
    other = User(email=f"other-{uuid4().hex[:6]}@example.com", hashed_password="x", is_active=True)
    async_session.add(other)
    await async_session.flush()
    passing = MEMORY_LIST_MAX_ITEMS + 2
    # What lasts is older than every passing fact: a page of the most recent alone
    # would leave it out.
    long_ago = 10 * passing
    async_session.add_all(
        [
            # More passing facts than a page carries, the newest being "passing 0".
            *(
                _memory(test_user, f"passing {index}", minutes=10 + index)
                for index in range(passing)
            ),
            _memory(test_user, "lasting", minutes=long_ago, category="preference", pinned=True),
            # A category may hold both lifetimes: it is counted once, as their sum.
            _memory(test_user, "a wedding", minutes=long_ago + 1, pinned=True),
            *(
                _memory(
                    test_user,
                    f"rule {index}",
                    minutes=2 * long_ago + index,
                    category=MemoryCategory.PROCEDURAL.value,
                    pinned=True,
                )
                for index in range(2)
            ),
            # Neither a fact that left the active set nor another account's is counted.
            Memory(
                user_id=test_user.id,
                content="corrected since",
                category="event",
                created_at=_NOW,
                invalidated_at=_NOW,
            ),
            _memory(other, "theirs", minutes=0, pinned=True),
        ]
    )
    await async_session.commit()

    async with _client(async_session, test_user) as client:
        answer = await client.get("/memories")

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["total"] == passing + 4
    assert body["parts"] == {"directives": 2, "lasting": 2, "passing": passing}
    assert body["by_category"] == {"event": passing + 1, "preference": 1, "procedural": 2}
    # The page is no larger than its published size, and it lists the strongest first:
    # the directives, the facts that last, then the passing ones, each newest first. So
    # what a cut leaves out is the oldest passing facts, never a rule the person set.
    listed = [item["content"] for item in body["items"]]
    assert len(listed) == MEMORY_LIST_MAX_ITEMS
    assert listed[:6] == ["rule 0", "rule 1", "lasting", "a wedding", "passing 0", "passing 1"]
    assert listed[-1] == f"passing {MEMORY_LIST_MAX_ITEMS - 5}"
    assert "theirs" not in listed


async def test_an_account_with_no_memory_reads_zeros(
    async_session: AsyncSession, test_user: User
) -> None:
    async with _client(async_session, test_user) as client:
        body = (await client.get("/memories")).json()

    assert (body["total"], body["items"], body["by_category"]) == (0, [], {})
    assert body["parts"] == {"directives": 0, "lasting": 0, "passing": 0}


async def test_one_category_s_list_states_that_category_s_exact_count(
    async_session: AsyncSession, test_user: User
) -> None:
    async_session.add_all(
        [
            _memory(test_user, "a taste", minutes=1, category="preference"),
            _memory(test_user, "a trip", minutes=2),
            _memory(test_user, "another trip", minutes=3),
        ]
    )
    await async_session.commit()

    async with _client(async_session, test_user) as client:
        body = (await client.get("/memories", params={"category": "event"})).json()

    assert [item["content"] for item in body["items"]] == ["a trip", "another trip"]
    assert body["total"] == 2
    # The counts beside it stay the whole account's.
    assert body["by_category"] == {"event": 2, "preference": 1}
    assert body["parts"] == {"directives": 0, "lasting": 0, "passing": 3}


async def test_a_category_outside_the_vocabulary_is_refused(
    async_session: AsyncSession, test_user: User
) -> None:
    """The filter is one of the declared categories, never a text someone typed."""
    async with _client(async_session, test_user) as client:
        answer = await client.get("/memories", params={"category": "not a category"})

    assert answer.status_code == 422
