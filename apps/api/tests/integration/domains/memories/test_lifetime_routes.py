"""The memory screen's lifetimes, through the real routes and PostgreSQL (ADR-415).

The person reads and sets their own count of days, sees how their directives are
read, lists the facts that faded and restores one. The routes are static paths under
``/memories``: none of them may be taken for a memory's identifier.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    MEMORY_PASSING_RETENTION_DAYS_DEFAULT,
    MEMORY_PASSING_RETENTION_DAYS_MAX,
    MEMORY_PASSING_RETENTION_DAYS_MIN,
)
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.memories.models import Memory
from src.domains.memories.router import router
from src.domains.users.models import User

pytestmark = pytest.mark.integration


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


async def _hold(async_session: AsyncSession, owner: User, content: str, **fields: object) -> UUID:
    values: dict[str, object] = {
        "category": "event",
        "pinned": False,
        "char_count": len(content),
        **fields,
    }
    row = Memory(user_id=owner.id, content=content, **values)
    async_session.add(row)
    await async_session.flush()
    return row.id


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value)


class TestTheSettings:
    async def test_they_say_the_count_its_bounds_and_how_the_directives_are_read(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        rules = ("Answer briefly", "Sign with my first name")
        for rule in rules:
            await _hold(async_session, test_user, rule, category="procedural", pinned=True)
        await _hold(async_session, test_user, "A trip in April")
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            answer = await client.get("/memories/settings")

        assert answer.status_code == 200
        assert answer.json() == {
            "passing_retention_days": MEMORY_PASSING_RETENTION_DAYS_DEFAULT,
            "passing_retention_days_min": MEMORY_PASSING_RETENTION_DAYS_MIN,
            "passing_retention_days_max": MEMORY_PASSING_RETENTION_DAYS_MAX,
            "forgotten_retention_days": settings.memory_invalidated_retention_days,
            "directives": {
                "count": len(rules),
                "total_chars": sum(len(rule) for rule in rules),
                "max_chars": settings.memory_directives_max_chars,
                "read_whole": True,
            },
        }

    async def test_directives_past_their_budget_are_said_not_read_whole(
        self,
        async_session: AsyncSession,
        test_user: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        rule = "Answer briefly"
        monkeypatch.setattr(settings, "memory_directives_max_chars", len(rule))
        await _hold(async_session, test_user, rule, category="procedural", pinned=True)
        await _hold(async_session, test_user, "Never", category="procedural", pinned=True)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            directives = (await client.get("/memories/settings")).json()["directives"]

        assert directives == {
            "count": 2,
            "total_chars": len(rule) + len("Never"),
            "max_chars": len(rule),
            "read_whole": False,
        }

    async def test_the_person_sets_the_count_and_the_day_shown_follows(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        created = datetime.now(UTC) - timedelta(days=3)
        identity = await _hold(async_session, test_user, "A trip in April", created_at=created)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            before = (await client.get(f"/memories/{identity}")).json()
            answer = await client.patch("/memories/settings", json={"passing_retention_days": 30})
            after = (await client.get(f"/memories/{identity}")).json()
            listed = (await client.get("/memories")).json()["items"]

        assert answer.status_code == 200
        assert answer.json()["passing_retention_days"] == 30
        await async_session.refresh(test_user)
        assert test_user.memory_passing_retention_days == 30
        default = timedelta(days=MEMORY_PASSING_RETENTION_DAYS_DEFAULT)
        assert _instant(before["fades_at"]) == created + default
        assert _instant(after["fades_at"]) == created + timedelta(days=30)
        assert [item["fades_at"] for item in listed] == [after["fades_at"]]

    async def test_no_day_is_shown_while_the_person_keeps_memory_off(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        """Nothing fades for that account, so the screen announces no day."""
        test_user.memory_enabled = False
        identity = await _hold(async_session, test_user, "A trip in April")
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            one = (await client.get(f"/memories/{identity}")).json()
            listed = (await client.get("/memories")).json()["items"]
            unpinned = await client.patch(f"/memories/{identity}/pin", json={"pinned": False})
            saved = (await client.get("/memories/settings")).json()

        assert one["pinned"] is False
        assert one["fades_at"] is None
        assert [item["fades_at"] for item in listed] == [None]
        assert unpinned.json()["fades_at"] is None
        assert saved["passing_retention_days"] == MEMORY_PASSING_RETENTION_DAYS_DEFAULT

    @pytest.mark.parametrize(
        "value",
        [
            MEMORY_PASSING_RETENTION_DAYS_MIN - 1,
            MEMORY_PASSING_RETENTION_DAYS_MAX + 1,
            "30",
            30.5,
            True,
            None,
        ],
    )
    async def test_a_count_outside_its_bounds_is_refused_and_nothing_changes(
        self, async_session: AsyncSession, test_user: User, value: object
    ) -> None:
        async with _client(async_session, test_user) as client:
            answer = await client.patch(
                "/memories/settings", json={"passing_retention_days": value}
            )

        assert answer.status_code == 422
        await async_session.refresh(test_user)
        assert test_user.memory_passing_retention_days == MEMORY_PASSING_RETENTION_DAYS_DEFAULT


class TestTheTrailOfFadedFacts:
    async def test_a_faded_fact_is_listed_then_restored(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        faded_on = datetime.now(UTC) - timedelta(days=2)
        identity = await _hold(
            async_session,
            test_user,
            "A trip, faded",
            created_at=datetime.now(UTC) - timedelta(days=400),
            invalidated_at=faded_on,
            forgotten=True,
        )
        await _hold(
            async_session,
            test_user,
            "Retired by a correction",
            invalidated_at=datetime.now(UTC) - timedelta(days=1),
        )
        await async_session.commit()
        trail = timedelta(days=settings.memory_invalidated_retention_days)

        async with _client(async_session, test_user) as client:
            listed = await client.get("/memories/forgotten")
            active_before = (await client.get("/memories")).json()["items"]
            restored = await client.post(f"/memories/{identity}/restore")
            listed_after = (await client.get("/memories/forgotten")).json()
            active_after = (await client.get("/memories")).json()["items"]

        assert listed.status_code == 200
        page = listed.json()
        assert page["total"] == 1
        (item,) = page["items"]
        assert item["id"] == str(identity)
        assert item["content"] == "A trip, faded" and item["category"] == "event"
        assert _instant(item["forgotten_at"]) == faded_on
        assert _instant(item["restorable_until"]) == faded_on + trail
        assert active_before == []

        assert restored.status_code == 200
        memory = restored.json()
        assert memory["id"] == str(identity) and memory["pinned"] is False
        # Its count of days starts again at the restore.
        assert _instant(memory["fades_at"]) > datetime.now(UTC) + timedelta(
            days=MEMORY_PASSING_RETENTION_DAYS_DEFAULT - 1
        )
        assert listed_after == {"items": [], "total": 0}
        assert [row["id"] for row in active_after] == [str(identity)]

    async def test_the_page_is_cut_and_the_total_stays_exact(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        for days in (3, 2, 1):
            await _hold(
                async_session,
                test_user,
                f"faded {days} days ago",
                invalidated_at=datetime.now(UTC) - timedelta(days=days),
                forgotten=True,
            )
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            page = (await client.get("/memories/forgotten", params={"limit": 2})).json()

        assert [item["content"] for item in page["items"]] == [
            "faded 1 days ago",
            "faded 2 days ago",
        ]
        assert page["total"] == 3

    @pytest.mark.parametrize("target", ["active", "retired", "unknown", "not-an-identifier"])
    async def test_only_a_faded_fact_of_the_account_is_restored(
        self, async_session: AsyncSession, test_user: User, target: str
    ) -> None:
        identifiers = {
            "active": str(await _hold(async_session, test_user, "Still active")),
            "retired": str(
                await _hold(
                    async_session,
                    test_user,
                    "Retired by a correction",
                    invalidated_at=datetime.now(UTC) - timedelta(days=1),
                )
            ),
            "unknown": str(uuid4()),
            "not-an-identifier": "not-an-identifier",
        }
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            answer = await client.post(f"/memories/{identifiers[target]}/restore")

        assert answer.status_code == 404
