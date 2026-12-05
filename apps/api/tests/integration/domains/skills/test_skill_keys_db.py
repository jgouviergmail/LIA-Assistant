"""The skill keys against REAL PostgreSQL (ADR-327 amendment 2026-12-04).

What only the database can prove:

- **who may keep a key**: the person's own skill, a system skill left
  available — never another person's, and a key typed for a system skill is
  read by its owner alone;
- **one key per name and scope**: writing a name again replaces the key, and
  the cap counts the scope's rows under the account's lock;
- **the key is encrypted at rest and never comes back**: a listing carries its
  last characters at most;
- **what a run carries**: a skill's own keys, then its plugin's — its own
  winning on a name — decrypted in one place;
- **a row goes with its scope**: an INSERT then a DELETE of the skill, of the
  plugin and of the account's rows, which is what makes the two-column CHECK
  safe (ADR-276: both actions CASCADE, nothing is ever left in between);
- **a key does not follow bytes that change hands**: the person's own skill
  replaced by one fetched from an address loses the keys typed for it, while an
  update through the same channel, or an edit in the chat, keeps them.

Everything runs inside the ``async_session`` fixture's transaction.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security.utils import decrypt_data
from src.domains.plugins.models import UserPlugin
from src.domains.skills import keys_service
from src.domains.skills.keys import MIN_SECRET_CHARS
from src.domains.skills.keys_repository import KeyScope, SkillKeyRepository
from src.domains.skills.keys_schemas import SkillKeyWrite
from src.domains.skills.keys_service import SkillKeyService, keys_for_run, offered_keys
from src.domains.skills.models import Skill, SkillKey, SkillProvenance
from src.domains.skills.preference_service import SkillPreferenceService
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User

pytestmark = pytest.mark.integration

KEY = "sk-live-0123456789abcdef"  # gitleaks:allow — a key nobody issued


async def _user(db: AsyncSession) -> User:
    user = User(
        email=f"keys_{uuid.uuid4().hex[:8]}@test.local",
        hashed_password="x",
        is_active=True,
        is_verified=True,
        is_superuser=False,
    )
    db.add(user)
    await db.flush()
    return user


async def _skill(
    db: AsyncSession,
    *,
    owner: uuid.UUID | None,
    name: str | None = None,
    plugin_id: uuid.UUID | None = None,
    admin_enabled: bool = True,
) -> Skill:
    skill = Skill(
        name=name or f"skill-{uuid.uuid4().hex[:8]}",
        is_system=owner is None,
        owner_id=owner,
        description="A test skill.",
        provenance="system" if owner is None else ("plugin" if plugin_id else "authored"),
        plugin_id=plugin_id,
        admin_enabled=admin_enabled,
    )
    db.add(skill)
    await db.flush()
    return skill


async def _plugin(db: AsyncSession, owner: uuid.UUID) -> UserPlugin:
    plugin = UserPlugin(
        user_id=owner, name=f"plugin-{uuid.uuid4().hex[:8]}", spec_version="1.0.0", manifest={}
    )
    db.add(plugin)
    await db.flush()
    return plugin


def _write(value: str = KEY, host: str = "api.notion.com", header: str = "Authorization") -> Any:
    return SkillKeyWrite(value=SecretStr(value), host=host, header_name=header)


async def _refusal(service: SkillKeyService, scope: KeyScope, name: str, write: Any) -> str:
    with pytest.raises(HTTPException) as caught:
        await service.put(scope, name, write)
    assert caught.value.status_code == 422
    detail = caught.value.detail
    assert isinstance(detail, dict)
    return str(detail["type"])


class TestWhoMayKeepAKey:
    async def test_ones_own_skill_and_an_available_system_skill_and_nothing_else(
        self, async_session: AsyncSession
    ) -> None:
        me, other = await _user(async_session), await _user(async_session)
        mine = await _skill(async_session, owner=me.id)
        theirs = await _skill(async_session, owner=other.id)
        shared = await _skill(async_session, owner=None)
        withdrawn = await _skill(async_session, owner=None, admin_enabled=False)
        service = SkillKeyService(async_session)

        assert await service.skill_scope(me.id, mine.id) == KeyScope(me.id, skill_id=mine.id)
        assert await service.skill_scope(me.id, shared.id) == KeyScope(me.id, skill_id=shared.id)
        # Another person's skill does not exist here; a withdrawn system skill neither.
        assert await service.skill_scope(me.id, theirs.id) is None
        assert await service.skill_scope(me.id, withdrawn.id) is None

    async def test_a_key_typed_for_a_system_skill_is_its_owners_alone(
        self, async_session: AsyncSession
    ) -> None:
        me, other = await _user(async_session), await _user(async_session)
        shared = await _skill(async_session, owner=None)
        service = SkillKeyService(async_session)
        await service.put(KeyScope(me.id, skill_id=shared.id), "NOTION_API_KEY", _write())

        theirs = await service.listing(
            KeyScope(other.id, skill_id=shared.id), network_available=True
        )
        assert theirs.keys == []
        rows = await SkillKeyRepository(async_session).for_run(
            other.id, skill_id=shared.id, plugin_id=None
        )
        assert list(rows) == []


class TestKeepingAKey:
    async def test_the_key_is_encrypted_at_rest_and_never_comes_back(
        self, async_session: AsyncSession
    ) -> None:
        me = await _user(async_session)
        scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        service = SkillKeyService(async_session)

        view = await service.put(scope, "NOTION_API_KEY", _write(host=" API.Notion.com "))

        row = (await async_session.execute(select(SkillKey))).scalar_one()
        assert KEY not in row.encrypted_value and decrypt_data(row.encrypted_value) == KEY
        # The host is stored in the exact form the proxy matches.
        assert (row.host, view.host) == ("api.notion.com", "api.notion.com")
        listing = await service.listing(scope, network_available=False)
        assert KEY not in listing.model_dump_json() and KEY not in view.model_dump_json()
        # Its last characters tell two keys apart, and nothing more.
        assert listing.keys[0].value_hint == KEY[-4:]
        assert (listing.network_available, listing.value_min_chars) == (False, MIN_SECRET_CHARS)

    async def test_a_short_key_shows_no_hint_at_all(self, async_session: AsyncSession) -> None:
        """Four characters of a twelve-character key would be a third of it."""
        me = await _user(async_session)
        scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        view = await SkillKeyService(async_session).put(scope, "SHORT_KEY", _write("abcdefgh1234"))
        assert view.value_hint == ""

    async def test_writing_a_name_again_replaces_the_key(self, async_session: AsyncSession) -> None:
        me = await _user(async_session)
        scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        service = SkillKeyService(async_session)
        await service.put(scope, "NOTION_API_KEY", _write())
        first = (await async_session.execute(select(SkillKey.id))).scalar_one()

        await service.put(
            scope, "NOTION_API_KEY", _write("another-key-9876543210", "api.other.example", "X-Key")
        )

        row = (await async_session.execute(select(SkillKey))).scalar_one()
        await async_session.refresh(row)
        assert row.id == first
        assert (row.host, row.header_name) == ("api.other.example", "X-Key")
        assert decrypt_data(row.encrypted_value) == "another-key-9876543210"

    async def test_the_cap_bounds_new_names_never_a_replacement(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "skill_keys_max_per_scope", 2)
        me = await _user(async_session)
        scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        other_scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        service = SkillKeyService(async_session)
        await service.put(scope, "FIRST_KEY", _write())
        await service.put(scope, "SECOND_KEY", _write())

        assert await _refusal(service, scope, "THIRD_KEY", _write()) == "skill_keys_limit_reached"
        # A known name takes its new key at the cap, and another skill has its own count.
        await service.put(scope, "FIRST_KEY", _write("replaced-key-0123456789"))
        await service.put(other_scope, "FIRST_KEY", _write())
        listing = await service.listing(scope, network_available=True)
        assert [key.name for key in listing.keys] == ["FIRST_KEY", "SECOND_KEY"]
        assert listing.max_keys == 2

    async def test_an_instance_that_keeps_none_refuses_every_key(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        me = await _user(async_session)
        scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        service = SkillKeyService(async_session)
        await service.put(scope, "KEPT_BEFORE", _write())
        monkeypatch.setattr(settings, "skill_keys_max_per_scope", 0)

        assert await _refusal(service, scope, "ANY_KEY", _write()) == "skill_keys_disabled"
        # Nor is a key kept before rewritten — whatever is typed, the answer is the same.
        assert await _refusal(service, scope, "KEPT_BEFORE", _write()) == "skill_keys_disabled"
        assert await _refusal(service, scope, "lower_case", _write()) == "skill_keys_disabled"
        # The switch removes the capability, never the record (ADR-280): it is
        # still read, and still withdrawn.
        listing = await service.listing(scope, network_available=True)
        assert ([key.name for key in listing.keys], listing.max_keys) == (["KEPT_BEFORE"], 0)
        await service.delete(scope, "KEPT_BEFORE")
        assert (await service.listing(scope, network_available=True)).keys == []

    @pytest.mark.parametrize(
        ("name", "write", "refused"),
        [
            ("lower_case", _write(), "skill_key_name_malformed"),
            ("HTTPS_PROXY", _write(), "skill_key_name_reserved"),
            ("A_KEY", _write(host="https://api.notion.com/v1"), "skill_key_host_malformed"),
            ("A_KEY", _write(header="Authorization: Bearer"), "skill_key_header_name_malformed"),
            ("A_KEY", _write("short"), "skill_key_value_too_short"),
            ("A_KEY", _write("two\nlines-of-a-key"), "skill_key_value_malformed"),
        ],
    )
    async def test_what_the_screen_must_correct_is_named_and_nothing_is_stored(
        self, async_session: AsyncSession, name: str, write: Any, refused: str
    ) -> None:
        me = await _user(async_session)
        scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        service = SkillKeyService(async_session)

        assert await _refusal(service, scope, name, write) == refused
        assert await SkillKeyRepository(async_session).count_for(scope) == 0

    async def test_a_key_is_forgotten_once(self, async_session: AsyncSession) -> None:
        me = await _user(async_session)
        scope = KeyScope(me.id, skill_id=(await _skill(async_session, owner=me.id)).id)
        service = SkillKeyService(async_session)
        await service.put(scope, "NOTION_API_KEY", _write())

        await service.delete(scope, "NOTION_API_KEY")

        assert await SkillKeyRepository(async_session).count_for(scope) == 0
        with pytest.raises(HTTPException) as caught:
            await service.delete(scope, "NOTION_API_KEY")
        assert caught.value.status_code == 404


class TestWhatARunCarries:
    @pytest.fixture(autouse=True)
    def _one_session(self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
        """The run's own short session is the test's: it reads rows not committed yet."""

        @asynccontextmanager
        async def session() -> AsyncIterator[AsyncSession]:
            yield async_session

        monkeypatch.setattr(keys_service, "get_db_context", session)

    async def test_a_skills_own_keys_then_its_plugins_its_own_winning_on_a_name(
        self, async_session: AsyncSession
    ) -> None:
        me = await _user(async_session)
        plugin = await _plugin(async_session, me.id)
        skill = await _skill(async_session, owner=me.id, name="notes", plugin_id=plugin.id)
        await _skill(async_session, owner=me.id, name="sibling", plugin_id=plugin.id)
        service = SkillKeyService(async_session)
        of_plugin = KeyScope(me.id, plugin_id=plugin.id)
        await service.put(
            of_plugin, "SHARED_KEY", _write("plugin-wide-key-000001", "api.shared.example")
        )
        await service.put(of_plugin, "NOTION_API_KEY", _write("plugin-notion-key-0002"))
        await service.put(
            KeyScope(me.id, skill_id=skill.id), "NOTION_API_KEY", _write("skill-notion-key-00003")
        )

        carried = {key.name: key for key in await keys_for_run(me.id, {"name": "notes"})}
        assert carried["NOTION_API_KEY"].value == "skill-notion-key-00003"
        assert (carried["SHARED_KEY"].value, carried["SHARED_KEY"].host) == (
            "plugin-wide-key-000001",
            "api.shared.example",
        )
        # A sibling skill of the plugin reads the plugin's keys, never its neighbour's.
        of_sibling = {key.name: key.value for key in await keys_for_run(me.id, {"name": "sibling"})}
        assert of_sibling == {
            "SHARED_KEY": "plugin-wide-key-000001",
            "NOTION_API_KEY": "plugin-notion-key-0002",
        }

    async def test_a_prompt_is_given_names_and_places_never_a_key(
        self, async_session: AsyncSession
    ) -> None:
        me = await _user(async_session)
        skill = await _skill(async_session, owner=me.id, name="notes")
        await SkillKeyService(async_session).put(
            KeyScope(me.id, skill_id=skill.id), "NOTION_API_KEY", _write(header="X-Api-Key")
        )

        (offered,) = await offered_keys(me.id, {"name": "notes"})
        assert (offered.name, offered.host, offered.header_name) == (
            "NOTION_API_KEY",
            "api.notion.com",
            "X-Api-Key",
        )
        assert KEY not in repr(offered)

    async def test_a_key_that_can_no_longer_be_decrypted_is_left_out(
        self, async_session: AsyncSession
    ) -> None:
        """The instance's encryption key changed: the command runs without it."""
        me = await _user(async_session)
        skill = await _skill(async_session, owner=me.id, name="notes")
        service = SkillKeyService(async_session)
        scope = KeyScope(me.id, skill_id=skill.id)
        await service.put(scope, "GOOD_KEY", _write())
        await service.put(scope, "LOST_KEY", _write())
        row = await SkillKeyRepository(async_session).named(scope, "LOST_KEY")
        assert row is not None
        row.encrypted_value = "not-a-fernet-token"
        await async_session.flush()

        assert [key.name for key in await keys_for_run(me.id, {"name": "notes"})] == ["GOOD_KEY"]
        # The listing still shows it, with no hint: the person can replace it.
        listing = await service.listing(scope, network_available=True)
        assert {key.name: key.value_hint for key in listing.keys} == {
            "GOOD_KEY": KEY[-4:],
            "LOST_KEY": "",
        }

    async def test_an_instance_that_keeps_none_carries_none(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        me = await _user(async_session)
        skill = await _skill(async_session, owner=me.id, name="notes")
        await SkillKeyService(async_session).put(
            KeyScope(me.id, skill_id=skill.id), "NOTION_API_KEY", _write()
        )
        monkeypatch.setattr(settings, "skill_keys_max_per_scope", 0)

        assert await keys_for_run(me.id, {"name": "notes"}) == ()


class TestBytesThatChangeHands:
    """A re-import updates the SAME row (the name is the identity): its keys would follow."""

    async def _reimported(
        self, db: AsyncSession, *, first: str, then: SkillProvenance | None
    ) -> list[str]:
        me = await _user(db)
        skill = await _skill(db, owner=me.id)
        skill.provenance = first
        await db.flush()
        await SkillKeyService(db).put(
            KeyScope(me.id, skill_id=skill.id), "NOTION_API_KEY", _write()
        )

        replaced = await SkillPreferenceService(db).create_skill_for_import(
            skill.name, "New bytes.", is_system=False, owner_id=me.id, provenance=then
        )

        assert replaced.id == skill.id
        return list((await db.execute(select(SkillKey.name))).scalars().all())

    async def test_ones_own_skill_replaced_from_an_address_loses_its_keys(
        self, async_session: AsyncSession
    ) -> None:
        """Third-party bytes never inherit a key typed for the person's own skill."""
        assert (
            await self._reimported(async_session, first="authored", then=SkillProvenance.URL) == []
        )

    @pytest.mark.parametrize(
        ("first", "then"),
        [
            ("url", SkillProvenance.URL),  # the same channel again: an update
            ("authored", SkillProvenance.AUTHORED),
            ("url", None),  # an edit in the chat keeps what it edits
        ],
    )
    async def test_an_update_and_a_chat_edit_keep_them(
        self, async_session: AsyncSession, first: str, then: SkillProvenance | None
    ) -> None:
        assert await self._reimported(async_session, first=first, then=then) == ["NOTION_API_KEY"]


class TestARowGoesWithItsScope:
    async def _keys(self, db: AsyncSession) -> int:
        return len((await db.execute(select(SkillKey.id))).scalars().all())

    async def test_a_deleted_skill_and_a_deleted_plugin_take_their_keys(
        self, async_session: AsyncSession
    ) -> None:
        me = await _user(async_session)
        plugin = await _plugin(async_session, me.id)
        skill = await _skill(async_session, owner=me.id, plugin_id=plugin.id)
        service = SkillKeyService(async_session)
        await service.put(KeyScope(me.id, skill_id=skill.id), "SKILL_KEY", _write())
        await service.put(KeyScope(me.id, plugin_id=plugin.id), "PLUGIN_KEY", _write())
        assert await self._keys(async_session) == 2

        await async_session.execute(delete(Skill).where(Skill.id == skill.id))
        assert await self._keys(async_session) == 1
        await async_session.execute(delete(UserPlugin).where(UserPlugin.id == plugin.id))
        assert await self._keys(async_session) == 0

    async def test_the_account_purge_takes_the_keys_typed_for_a_system_skill(
        self, async_session: AsyncSession
    ) -> None:
        """The user row is soft-deleted: no cascade would ever reach them."""
        me, other = await _user(async_session), await _user(async_session)
        shared = await _skill(async_session, owner=None)
        service = SkillKeyService(async_session)
        await service.put(KeyScope(me.id, skill_id=shared.id), "MINE", _write())
        await service.put(KeyScope(other.id, skill_id=shared.id), "THEIRS", _write())

        statements = dict(build_purge_statements(me.id))
        await async_session.execute(statements["skill_keys"])

        remaining = (await async_session.execute(select(SkillKey.name))).scalars().all()
        assert remaining == ["THEIRS"]

    @pytest.mark.parametrize("both", [True, False])
    async def test_a_row_names_exactly_one_scope(
        self, async_session: AsyncSession, both: bool
    ) -> None:
        me = await _user(async_session)
        plugin = await _plugin(async_session, me.id)
        skill = await _skill(async_session, owner=me.id)
        async_session.add(
            SkillKey(
                user_id=me.id,
                skill_id=skill.id if both else None,
                plugin_id=plugin.id if both else None,
                name="A_KEY",
                host="api.notion.com",
                header_name="Authorization",
                encrypted_value="x",
            )
        )
        with pytest.raises(IntegrityError, match="ck_skill_keys_one_scope"):
            await async_session.flush()
        await async_session.rollback()
