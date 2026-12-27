"""The assistant's switches of the notification grid, on real PostgreSQL (ADR-406).

A change names switches, is prepared from the grid as it stood, and is written only if those
switches still hold, through the settings' own door, so the screen reads what the assistant
wrote. It is reversible personalisation: the tool saves it directly, files one reversible
effect, shows no confirmation card. A switch of an event the account does not receive is
refused.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import ResourceConflictError
from src.domains.agents.application.catalogue_registration import APPLICATION_MANIFESTS
from src.domains.agents.application.notification_preference_schemas import (
    NotificationPreferencesPatch,
)
from src.domains.agents.application.notification_preferences import (
    execute_notification_preferences,
    prepare_notification_preferences,
    read_notification_preferences,
)
from src.domains.agents.effects.models import AgentEffect
from src.domains.agents.effects.runtime import reset_policy_cache
from src.domains.agents.effects.scope import EffectScope, effect_scope
from src.domains.agents.registry import get_global_registry
from src.domains.agents.tools import application_notification_tools
from src.domains.agents.tools.tool_registry import get_tool_strict, register_external_tool
from src.domains.notifications import preference_service
from src.domains.notifications.assistant_grid import AssistantGridDoor
from src.domains.notifications.preference_service import NotificationPreferenceService
from src.domains.notifications.preferences_schemas import NotificationChannelUpdate
from src.domains.shared.notification_events import NotificationChannel, NotificationEvent
from src.domains.shared.notification_grid import install_notification_grid
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from tests.fixtures.factories import UserFactory
from tests.helpers.runtime_context import make_tool_runtime
from tests.integration.application_runtime_context import installed_runtime_context

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("agent_registry")]

_TOOL = "update_lia_notification_preferences_tool"


@pytest.fixture(autouse=True)
def _tools_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "application_tools_enabled", True)


@pytest.fixture(autouse=True)
def _grid_door() -> None:
    # What the boot installs (`registries._install_notification_grid`): the tools reach the
    # grid through the shared port, never by importing `notifications` (F009).
    install_notification_grid(AssistantGridDoor())


async def _person(db: AsyncSession, *, superuser: bool = False) -> User:
    user = UserFactory.create(is_superuser=superuser)
    db.add(user)
    await db.flush()
    return user


def _flip(*switches: tuple[str, str, bool]) -> NotificationPreferencesPatch:
    return NotificationPreferencesPatch.model_validate(
        {
            "changes": [
                {"event": event, "channel": channel, "enabled": enabled}
                for event, channel, enabled in switches
            ]
        }
    )


async def _rows(db: AsyncSession, user: User) -> dict[str, tuple[bool, bool, bool]]:
    grid = await NotificationPreferenceService(db).grid(user.id, superuser=user.is_superuser)
    return {row.event.value: (row.push, row.toast, row.banner) for row in grid.events}


async def test_the_read_is_the_settings_grid(async_session: AsyncSession) -> None:
    user = await _person(async_session)

    grid = await read_notification_preferences(async_session, user.id)

    assert NotificationEvent.INCIDENT not in {row.event for row in grid.events}
    assert all(row.push and row.toast and row.banner for row in grid.events)


async def test_a_change_writes_only_the_named_switches(async_session: AsyncSession) -> None:
    user = await _person(async_session)

    draft = await prepare_notification_preferences(
        async_session, user.id, _flip(("sms", "push", False), ("interest", "banner", False))
    )
    assert draft.before == {"changes": {"sms.push": True, "interest.banner": True}}
    assert draft.after == {"changes": {"sms.push": False, "interest.banner": False}}
    receipt = PreferenceWriteReceipt()
    await execute_notification_preferences(async_session, user.id, draft, receipt)

    assert receipt.committed and not receipt.no_op
    rows = await _rows(async_session, user)
    assert rows["sms"] == (False, True, True)
    assert rows["interest"] == (True, True, False)
    assert rows["reminder"] == (True, True, True)


async def test_a_change_never_writes_over_a_switch_changed_since(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    stale = await prepare_notification_preferences(
        async_session, user.id, _flip(("reminder", "toast", False))
    )
    # Meanwhile the person turned it off and on again on the screen, then off for good:
    # the switch the change was prepared from no longer holds.
    await NotificationPreferenceService(async_session).switch(
        user.id,
        NotificationChannelUpdate(
            event=NotificationEvent.REMINDER, channel=NotificationChannel.TOAST, enabled=False
        ),
        superuser=False,
    )
    await async_session.flush()

    with pytest.raises(ResourceConflictError):
        await execute_notification_preferences(
            async_session, user.id, stale, PreferenceWriteReceipt()
        )


async def test_a_change_already_in_place_writes_nothing(async_session: AsyncSession) -> None:
    user = await _person(async_session)
    await NotificationPreferenceService(async_session).switch(
        user.id,
        NotificationChannelUpdate(
            event=NotificationEvent.ROUTINE, channel=NotificationChannel.BANNER, enabled=False
        ),
        superuser=False,
    )
    await async_session.flush()

    draft = await prepare_notification_preferences(
        async_session, user.id, _flip(("routine", "banner", False))
    )
    receipt = PreferenceWriteReceipt()
    await execute_notification_preferences(async_session, user.id, draft, receipt)

    assert receipt.committed and receipt.no_op
    assert (await _rows(async_session, user))["routine"] == (True, True, False)


async def test_an_event_the_account_does_not_receive_is_refused(
    async_session: AsyncSession,
) -> None:
    person = await _person(async_session)
    administrator = await _person(async_session, superuser=True)

    with pytest.raises(ValueError, match="does not receive"):
        await prepare_notification_preferences(
            async_session, person.id, _flip(("incident", "push", False))
        )
    draft = await prepare_notification_preferences(
        async_session, administrator.id, _flip(("incident", "push", False))
    )
    assert draft.before == {"changes": {"incident.push": True}}


async def test_the_email_is_not_switched_on_for_an_account_with_no_mailbox_for_lia(
    async_session: AsyncSession,
) -> None:
    """Spec 2026-12-23: the assistant is told at once, before any change is prepared — the
    settings' own door would refuse it at the write. Switching it off is never refused."""
    person = await _person(async_session)

    grid = await read_notification_preferences(async_session, person.id)
    assert not grid.email_available and not any(row.email for row in grid.events)
    with pytest.raises(ValueError, match="mailbox for LIA"):
        await prepare_notification_preferences(
            async_session,
            person.id,
            _flip(("reminder", "push", False), ("reminder", "email", True)),
        )
    draft = await prepare_notification_preferences(
        async_session, person.id, _flip(("reminder", "email", False))
    )
    assert draft.before == {"changes": {"reminder.email": False}}


async def test_the_email_is_switched_on_for_an_account_whose_mailbox_is_active(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def available(db: AsyncSession, user_id: object) -> bool:
        return True

    monkeypatch.setattr(preference_service, "email_channel_available", available)
    person = await _person(async_session)

    draft = await prepare_notification_preferences(
        async_session, person.id, _flip(("reminder", "email", True))
    )
    await execute_notification_preferences(
        async_session, person.id, draft, PreferenceWriteReceipt()
    )

    grid = await read_notification_preferences(async_session, person.id)
    by_event = {row.event.value: row.email for row in grid.events}
    assert grid.email_available and by_event["reminder"] is True
    # Its neighbours keep the default: the e-mail is switched event by event.
    assert by_event["routine"] is False


async def test_the_tool_saves_directly_and_files_one_reversible_effect(
    async_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    await async_session.commit()
    actor_id = test_user.id

    @asynccontextmanager
    async def database() -> AsyncIterator[AsyncSession]:
        try:
            yield async_session
            await async_session.commit()
        except BaseException:
            await async_session.rollback()
            raise

    monkeypatch.setattr(application_notification_tools, "get_db_context", database)
    for source in ("reversible_execution", "draft_execution"):
        monkeypatch.setattr(f"src.domains.agents.application.{source}.get_db_context", database)
    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", database)
    registry = get_global_registry()
    if not any(manifest.name == _TOOL for manifest in registry.list_tool_manifests()):
        registry.register_tool_manifest(
            next(manifest for manifest in APPLICATION_MANIFESTS if manifest.name == _TOOL)
        )
    # The registered object is the decorated tool; the module names it as the catalogue does.
    register_external_tool(getattr(application_notification_tools, _TOOL))
    tool: Any = get_tool_strict(_TOOL)
    reset_policy_cache()
    queue: asyncio.Queue[object] = asyncio.Queue()
    scope = EffectScope(run_id=str(uuid4()), idempotency_key=str(uuid4()))
    with (
        installed_runtime_context(user_id=actor_id, side_channel_queue=queue),
        effect_scope(scope),
    ):
        runtime = make_tool_runtime(user_id=actor_id, store=InMemoryStore())
        output = await tool.coroutine(
            patch={"changes": [{"event": "heartbeat", "channel": "push", "enabled": False}]},
            runtime=runtime,
        )

    assert output.success and not output.registry_updates
    assert not output.metadata.get("requires_confirmation")
    assert (await _rows(async_session, test_user))["heartbeat"] == (False, True, True)
    effects = list(
        (
            await async_session.scalars(select(AgentEffect).where(AgentEffect.user_id == actor_id))
        ).all()
    )
    assert len(effects) == 1 and effects[0].mutation_policy == "reversible"
