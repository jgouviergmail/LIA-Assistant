"""The sign-ins a person kept, on real PostgreSQL (ADR-403).

Kept once per site (keeping again replaces it), encrypted at rest, loaded only while it lasts
and only where the context has none of the site's own cookies, listed and forgotten by its
owner alone — another account's is « not found » — and gone with the account.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.browser import site_sessions
from src.domains.agents.browser.site_session_models import BrowserSiteSession
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User

pytestmark = pytest.mark.integration


def _cookie(value: str, domain: str = ".shop.example") -> dict[str, Any]:
    return {
        "name": "sid",
        "value": value,
        "domain": domain,
        "path": "/",
        "expires": -1.0,
        "httpOnly": True,
        "secure": True,
        "sameSite": "Lax",
    }


def _context(cookies: list[dict[str, Any]]) -> MagicMock:
    """A browser context holding ``cookies``; what is added is recorded."""
    context = MagicMock()
    context.cookies = AsyncMock(return_value=cookies)
    context.add_cookies = AsyncMock()
    return context


@pytest.fixture(autouse=True)
def _one_session(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """The module's short sessions are the test's own (rolled back at its end)."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield db_session

    monkeypatch.setattr(site_sessions, "get_db_context", session)


async def test_a_kept_sign_in_is_encrypted_one_per_site_and_kept_again_in_place(
    db_session: AsyncSession, test_user: User
) -> None:
    url = "https://www.shop.example/account"
    assert await site_sessions.keep(test_user.id, _context([_cookie("first")]), url)
    assert await site_sessions.keep(test_user.id, _context([_cookie("second")]), url)

    rows = (
        (
            await db_session.execute(
                select(BrowserSiteSession).where(BrowserSiteSession.user_id == test_user.id)
            )
        )
        .scalars()
        .all()
    )

    assert [row.site for row in rows] == ["shop.example"]
    assert "second" not in rows[0].cookies_encrypted  # encrypted at rest
    restored = _context([])
    assert await site_sessions.restore(test_user.id, restored, "https://shop.example/basket")
    (added,), _ = restored.add_cookies.call_args
    assert [cookie["value"] for cookie in added] == ["second"]


async def test_nothing_is_kept_without_the_sites_cookies(test_user: User) -> None:
    other_site = _context([_cookie("elsewhere", domain=".other.example")])

    assert await site_sessions.keep(test_user.id, other_site, "https://shop.example/") is False


async def test_it_is_loaded_only_while_it_lasts_and_never_over_the_sites_own(
    db_session: AsyncSession, test_user: User
) -> None:
    await site_sessions.keep(test_user.id, _context([_cookie("kept")]), "https://shop.example/")

    fresher = _context([_cookie("the-sites-own")])
    assert await site_sessions.restore(test_user.id, fresher, "https://shop.example/") is False
    fresher.add_cookies.assert_not_awaited()

    await db_session.execute(
        update(BrowserSiteSession)
        .where(BrowserSiteSession.user_id == test_user.id)
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    expired = _context([])
    assert await site_sessions.restore(test_user.id, expired, "https://shop.example/") is False
    expired.add_cookies.assert_not_awaited()


async def test_it_is_listed_and_forgotten_by_its_owner_alone(
    db_session: AsyncSession, test_user: User
) -> None:
    await site_sessions.keep(test_user.id, _context([_cookie("kept")]), "https://shop.example/")
    (row,) = await site_sessions.kept_sites(db_session, test_user.id)

    assert await site_sessions.kept_sites(db_session, uuid4()) == []
    assert await site_sessions.forget(db_session, uuid4(), row.id) is False
    assert await site_sessions.forget(db_session, test_user.id, row.id) is True
    assert await site_sessions.kept_sites(db_session, test_user.id) == []


async def test_the_account_purge_takes_them(db_session: AsyncSession, test_user: User) -> None:
    """Account deletion soft-deletes the user row: no cascade fires, the purge deletes them."""
    await site_sessions.keep(test_user.id, _context([_cookie("kept")]), "https://shop.example/")

    statements = dict(build_purge_statements(test_user.id))
    await db_session.execute(statements["browser_site_sessions"])

    remaining = (
        (
            await db_session.execute(
                select(BrowserSiteSession).where(BrowserSiteSession.user_id == test_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert remaining == []
