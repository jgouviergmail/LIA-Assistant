"""A server's product icon on real PostgreSQL: looked up once per address, written once.

One row per server, apart from the server's own row (whose every column the chat's
confirmations sign: an icon arriving between a proposal and its confirmation must not
read as « the server changed »). A lookup is CLAIMED before the web is asked — one per
address, two tabs never both look — and its result is written only on that claim. The
Python rule the page reads (« is a lookup due? ») and the SQL claim are one rule, proven
equal case by case. Proven on the statements themselves: a mocked session never runs a
conflict clause, a CHECK or a cascade.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MCP_SERVER_ICON_RETRY_DAYS
from src.domains.user_mcp.icon_lookup import address_digest, icon_view
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.server_icon_repository import UserMCPServerIconRepository
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

URL = "https://mcp.example.test/mcp"
ICON = "data:image/webp;base64,UklGRg=="


async def _server(db: AsyncSession, name: str = "Notes") -> UUID:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    server = UserMCPServer(user_id=user.id, name=name, url=URL)
    db.add(server)
    await db.flush()
    return server.id


async def test_one_lookup_per_address_and_its_result_written_on_its_claim(
    async_session: AsyncSession,
) -> None:
    server_id = await _server(async_session)
    repo = UserMCPServerIconRepository(async_session)
    now = datetime.now(UTC)

    claimed = await repo.claim(server_id, address_digest(URL), now)
    assert claimed is not None
    assert await repo.claim(server_id, address_digest(URL), now) is None
    # A stale claim (another lookup took over) writes nothing.
    assert not await repo.store(server_id, address_digest(URL), now - timedelta(seconds=1), ICON)
    assert await repo.store(server_id, address_digest(URL), claimed, ICON)

    stored = (await repo.for_servers([server_id]))[server_id]
    assert stored.icon == ICON
    assert stored.address_digest == address_digest(URL)


async def test_another_address_takes_over_and_clears_the_old_icon(
    async_session: AsyncSession,
) -> None:
    server_id = await _server(async_session)
    repo = UserMCPServerIconRepository(async_session)
    first = await repo.claim(server_id, address_digest(URL), datetime.now(UTC))
    assert first is not None
    await repo.store(server_id, address_digest(URL), first, ICON)

    moved = await repo.claim(server_id, address_digest(URL + "/v2"), datetime.now(UTC))

    assert moved is not None
    stored = (await repo.for_servers([server_id]))[server_id]
    assert stored.icon is None
    # The old address's lookup, still running, cannot write over the new one.
    assert not await repo.store(server_id, address_digest(URL), first, ICON)


async def test_only_an_icon_shaped_value_is_stored(async_session: AsyncSession) -> None:
    server_id = await _server(async_session)
    repo = UserMCPServerIconRepository(async_session)
    claimed = await repo.claim(server_id, address_digest(URL), datetime.now(UTC))
    assert claimed is not None

    with pytest.raises(IntegrityError):
        async with async_session.begin_nested():
            await repo.store(server_id, address_digest(URL), claimed, "https://evil.example/i.png")


async def test_the_page_s_rule_and_the_claim_agree(async_session: AsyncSession) -> None:
    """Five states, one verdict each: due on the page ⇔ claimable in SQL."""
    now = datetime.now(UTC)
    old = now - timedelta(days=MCP_SERVER_ICON_RETRY_DAYS, seconds=1)
    recent = now - timedelta(days=MCP_SERVER_ICON_RETRY_DAYS - 1)
    cases = {
        "never looked up": None,
        "looked up for another address": (address_digest(URL + "/old"), ICON, recent),
        "found here": (address_digest(URL), ICON, old),
        "nothing found, recently": (address_digest(URL), None, recent),
        "nothing found, long ago": (address_digest(URL), None, old),
    }
    for label, state in cases.items():
        server_id = await _server(async_session, label)
        repo = UserMCPServerIconRepository(async_session)
        if state is not None:
            digest, icon, at = state
            await repo.claim(server_id, digest, at)
            if icon is not None:
                await repo.store(server_id, digest, at, icon)
        row = (await repo.for_servers([server_id])).get(server_id)

        due = icon_view(URL, row, now=now).due
        claimed = await repo.claim(server_id, address_digest(URL), now) is not None

        assert due == claimed, label


async def test_icons_are_read_per_server_and_leave_with_their_server(
    async_session: AsyncSession,
) -> None:
    kept, deleted = await _server(async_session, "Kept"), await _server(async_session, "Gone")
    repo = UserMCPServerIconRepository(async_session)
    for server_id in (kept, deleted):
        await repo.claim(server_id, address_digest(URL), datetime.now(UTC))

    await async_session.execute(
        text("DELETE FROM user_mcp_servers WHERE id = :id"), {"id": deleted}
    )

    assert set(await repo.for_servers([kept, deleted])) == {kept}
    assert await repo.for_servers([]) == {}
