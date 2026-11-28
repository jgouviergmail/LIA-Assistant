"""Weather history counts and pages share one SQL snapshot, including empty pages."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.shared.display_query import DisplayQuery
from src.domains.users.models import User
from src.domains.weather_alerts.models import FiringKind, WeatherAlertFiring
from src.domains.weather_alerts.repository import WeatherAlertFiringRepository
from src.domains.weather_alerts.vocabulary import AlertPlace
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


_NOW = datetime(2026, 11, 21, tzinfo=UTC)


async def _add(
    db: AsyncSession, owner: UUID, key: str, *, title: str = "Wind", claimed_at: datetime = _NOW
) -> UUID:
    row = WeatherAlertFiring(
        user_id=owner,
        kind=FiringKind.OFFICIAL,
        dedup_key=key,
        place=AlertPlace.HOME,
        title=title,
        severity="severe",
        event_at=_NOW,
        claimed_at=claimed_at,
    )
    db.add(row)
    await db.flush()
    return row.id


@pytest.mark.parametrize("offset", [0, 1, 2, 3, 1_000_000])
async def test_history_keeps_an_exact_total_without_loading_the_skipped_rows(
    async_session: AsyncSession,
    test_user: User,
    offset: int,
) -> None:
    owner = test_user.id
    identities = sorted(
        [await _add(async_session, owner, f"fact:{index}") for index in range(3)], reverse=True
    )
    other = UserFactory.create()
    async_session.add(other)
    await async_session.flush()
    await _add(async_session, other.id, "other")
    async_session.expunge_all()
    statements: list[str] = []

    def observe(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            statements.append(statement)

    connection = (await async_session.connection()).sync_connection
    event.listen(connection, "before_cursor_execute", observe)
    try:
        page, total = await WeatherAlertFiringRepository(async_session).page_for_user(
            owner, limit=1, offset=offset
        )
    finally:
        event.remove(connection, "before_cursor_execute", observe)
    assert total == len(identities)
    assert [row.id for row in page] == identities[offset : offset + 1]
    # Separate READ COMMITTED statements cannot vouch for one page's count.
    assert len(statements) == 1
    assert len(async_session.identity_map) == len(page)


async def test_history_search_sorts_and_counts_the_whole_owned_set_at_the_cut(
    async_session: AsyncSession, test_user: User
) -> None:
    owner = test_user.id
    await _add(async_session, owner, "wind", title="Rafales")
    await _add(async_session, owner, "heat-evening", title="Chaleur été soir")
    morning = await _add(async_session, owner, "heat-morning", title="Chaleur été matin")
    await _add(
        async_session, owner, "new", title="Alerte été", claimed_at=_NOW + timedelta(hours=1)
    )
    other = UserFactory.create()
    async_session.add(other)
    await async_session.flush()
    await _add(async_session, other.id, "other", title="Alerte été chez quelqu’un d’autre")

    repo = WeatherAlertFiringRepository(async_session)
    page, total = await repo.page_for_user(
        owner, limit=1, offset=0, criteria=DisplayQuery(q="ete", sort="name", as_of=_NOW)
    )

    assert await repo.count_for_user(owner) == 4
    assert total == 2
    assert [row.id for row in page] == [morning]
