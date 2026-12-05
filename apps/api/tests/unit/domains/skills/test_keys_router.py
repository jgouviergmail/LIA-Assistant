"""The doors of a skill's and a plugin's keys (ADR-327 amendment 2026-12-04).

Two boundaries the storage tests cannot see:

- **the switch refuses the ACT, never the record** (ADR-280): with the skills
  switched off, nobody keeps a new key — and everybody still reads what they
  stored and still deletes it. A key is a secret: a switch must never leave a
  person unable to withdraw one;
- **whose keys**: a skill the account may not keep keys for, a plugin somebody
  else installed, do not exist here (404) — before anything is read or written.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ResourceNotFoundError
from src.domains.plugins import keys_router as plugin_keys
from src.domains.skills import keys_router as skill_keys
from src.domains.skills.keys_repository import KeyScope
from src.domains.skills.keys_schemas import SkillKeyWrite
from src.domains.users.models import User
from tests._routes import served_routes

pytestmark = pytest.mark.unit

WRITE = SkillKeyWrite(value=SecretStr("sk-live-0123456789abcdef"), host="api.notion.com")


def _someone() -> User:
    """An account as a route receives it: its id is all these doors read."""
    account = MagicMock(spec=User)
    account.id = uuid4()
    return account


def _session() -> AsyncSession:
    """The request's session: handed on to doubles, never asked anything here."""
    return MagicMock(spec=AsyncSession)


def _guards(route: Any) -> set[str]:
    """The capabilities one route refuses without."""
    return {
        name.removeprefix("require_capability_")
        for dependency in getattr(route, "dependencies", []) or []
        if (name := getattr(getattr(dependency, "dependency", None), "__name__", "")).startswith(
            "require_capability_"
        )
    }


@pytest.mark.parametrize("router", [skill_keys.router, plugin_keys.router])
def test_the_switch_refuses_keeping_a_key_and_never_reading_or_deleting_one(router: Any) -> None:
    by_method = {
        method: _guards(route) for route in served_routes(router) for method in route.methods
    }
    assert by_method["PUT"] == {"skills"}
    assert by_method["GET"] == set() and by_method["DELETE"] == set()
    # No router-wide guard either: it would close the record with the act.
    assert _guards(router) == set()


class TestWhoseKeys:
    async def test_a_skill_the_account_may_not_keep_keys_for_does_not_exist(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        service = SimpleNamespace(
            skill_scope=AsyncMock(return_value=None),
            listing=AsyncMock(),
            put=AsyncMock(),
            delete=AsyncMock(),
        )
        monkeypatch.setattr(skill_keys, "SkillKeyService", lambda db: service)
        monkeypatch.setattr(skill_keys, "network_available", AsyncMock(return_value=True))
        user, db, skill_id = _someone(), _session(), uuid4()

        for call in (
            skill_keys.list_skill_keys(skill_id, user=user, db=db),
            skill_keys.put_skill_key(skill_id, WRITE, name="A_KEY", user=user, db=db),
            skill_keys.delete_skill_key(skill_id, name="A_KEY", user=user, db=db),
        ):
            with pytest.raises(ResourceNotFoundError):
                await call
        # Nothing was read, kept or forgotten for it.
        service.listing.assert_not_awaited()
        service.put.assert_not_awaited()
        service.delete.assert_not_awaited()

    @pytest.mark.parametrize("found", ["absent", "somebody_elses"])
    async def test_a_plugin_somebody_else_installed_does_not_exist(
        self, monkeypatch: pytest.MonkeyPatch, found: str
    ) -> None:
        user, db = _someone(), _session()
        plugin = None if found == "absent" else SimpleNamespace(id=uuid4(), user_id=uuid4())
        monkeypatch.setattr(
            plugin_keys,
            "UserPluginRepository",
            lambda db: SimpleNamespace(get_by_id=AsyncMock(return_value=plugin)),
        )
        service = SimpleNamespace(listing=AsyncMock(), put=AsyncMock(), delete=AsyncMock())
        monkeypatch.setattr(plugin_keys, "SkillKeyService", lambda db: service)
        monkeypatch.setattr(plugin_keys, "network_available", AsyncMock(return_value=True))

        with pytest.raises(ResourceNotFoundError):
            await plugin_keys.put_plugin_key(uuid4(), WRITE, name="A_KEY", user=user, db=db)
        with pytest.raises(ResourceNotFoundError):
            await plugin_keys.list_plugin_keys(uuid4(), user=user, db=db)
        service.put.assert_not_awaited()
        service.listing.assert_not_awaited()

    async def test_ones_own_plugin_is_the_scope_its_skills_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        user = _someone()
        plugin = SimpleNamespace(id=uuid4(), user_id=user.id)
        monkeypatch.setattr(
            plugin_keys,
            "UserPluginRepository",
            lambda db: SimpleNamespace(get_by_id=AsyncMock(return_value=plugin)),
        )
        service = SimpleNamespace(put=AsyncMock(return_value="kept"))
        monkeypatch.setattr(plugin_keys, "SkillKeyService", lambda db: service)

        kept = await plugin_keys.put_plugin_key(
            plugin.id, WRITE, name="A_KEY", user=user, db=_session()
        )

        assert kept == "kept"
        service.put.assert_awaited_once_with(
            KeyScope(user_id=user.id, plugin_id=plugin.id), "A_KEY", WRITE
        )
