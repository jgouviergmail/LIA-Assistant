"""The administration's two searches over accounts read what was typed literally — on PostgreSQL.

Both go through the one door that reads a name as ONE string
(``core.sql_search.containing``): case- and accent-insensitive, and neither ``_`` nor
``%`` a wildcard, whichever width the keyboard typed them in. The autocomplete escaped
nothing until 2026-12-24, and the list escaped BEFORE ``unaccent()`` folded the
full-width signs into wildcards.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.users.models import User
from src.domains.users.repository import UserRepository
from src.domains.users.schemas import UserSearchParams
from src.domains.users.service import UserService

pytestmark = pytest.mark.integration

#: What only this module's accounts hold: a base that seeds accounts of its own never
#: answers for them.
_MARK = "zq7admin"
_UNDERSCORE = f"jean_dupont.{_MARK}@example.com"
_NO_UNDERSCORE = f"jeanXdupont.{_MARK}@example.com"
_RATE = f"rate.{_MARK}@example.com"
_AMOUNT = f"amount.{_MARK}@example.com"


async def _accounts(db: AsyncSession) -> None:
    for email, full_name in (
        (_UNDERSCORE, "Gérard Dupont"),
        (_NO_UNDERSCORE, "Jean Dupont"),
        (_RATE, "Remise 50% zq7"),
        (_AMOUNT, "Remise 500 zq7"),
    ):
        db.add(
            User(
                email=email,
                full_name=full_name,
                hashed_password="x",
                is_active=True,
                is_verified=True,
            )
        )
    await db.flush()


async def _autocompleted(db: AsyncSession, query: str) -> set[str]:
    users = await UserRepository(db).search_for_autocomplete(query, limit=50)
    return {user.email for user in users if _MARK in user.email}


async def _listed(db: AsyncSession, query: str) -> set[str]:
    answer = await UserService(db).search_users(
        UserSearchParams(q=query, page_size=100), admin_user_id=uuid4()
    )
    return {user.email for user in answer.users if _MARK in user.email}


@pytest.mark.parametrize("found", [_autocompleted, _listed], ids=["autocomplete", "list"])
async def test_an_account_search_reads_what_was_typed_literally(
    async_session: AsyncSession, found: object
) -> None:
    await _accounts(async_session)
    assert callable(found)

    # Accents and case do not matter, on the name or the address.
    assert await found(async_session, "gerard dupont") == {_UNDERSCORE}
    assert await found(async_session, f"JEAN_DUPONT.{_MARK}") == {_UNDERSCORE}
    # `_` is what an address holds, never « any character ».
    assert await found(async_session, "jean_d") == {_UNDERSCORE}
    # `%` is what a rate holds, never « anything »: « 500 » is another account.
    assert await found(async_session, "50% zq7") == {_RATE}
    # Full-width signs fold to the ASCII ones — and are still read literally.
    assert await found(async_session, "50％ zq7") == {_RATE}
    assert await found(async_session, "jean＿d") == {_UNDERSCORE}
