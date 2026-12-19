"""A person's Media place, read on a short session of its own (PostgreSQL).

``media/person_place.read_person_place`` is the one door the feed reads the Media country
through: the choices are read on the application's own session, which commits and closes,
and the place keeps them afterwards. Proven on the real session door, never on a double.
"""

from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.media.countries import country, default_country_for
from src.domains.media.person_place import read_person_place
from src.domains.media.preferences import update_preferences
from src.domains.media.schemas import MediaPreferencesUpdate
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_the_place_is_the_persons_own_choice_kept_past_its_session(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    chose = await commit_owner(async_engine, committed_user_ids)
    never_chose = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        await update_preferences(db, chose, "fr", MediaPreferencesUpdate(country="DE"))
        await db.commit()

    place = await read_person_place(chose, "fr")
    default = await read_person_place(never_chose, "fr")

    declared = country("DE")
    assert place is not None and declared is not None
    assert (place.code, place.zone) == ("DE", ZoneInfo(declared.zone))
    # Read once the door's session has committed and closed: the choices stayed.
    assert place.preferences is not None and place.preferences.country == "DE"
    # Someone else's choice is never read: who chose nothing reads their language's country.
    assert default is not None and default.preferences is None
    assert default.code == default_country_for("fr")
