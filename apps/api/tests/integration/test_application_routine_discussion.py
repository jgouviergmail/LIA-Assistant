"""The assistant names the discussion a routine runs in (ADR-378 amendment 2026-12-18).

A name is resolved where a person sees it — the card — and frozen there: the
confirmation writes exactly the discussion the card named, so an edit is never
refused as stale for a name the write resolved and the card did not. Proved on
PostgreSQL, through the production preparation and confirmed writers.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.conversation_target import ConversationKind
from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS
from src.core.recurrence import DailyTimes, RecurrenceSpec, TimeOfDay
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.routine_create_schemas import RoutineCreateRequest
from src.domains.agents.application.routine_creation import (
    execute_routine_creation,
    prepare_routine_creation,
)
from src.domains.agents.application.routine_execution import prepare_routine_launch
from src.domains.agents.application.routine_run_schemas import RoutineRunRequest
from src.domains.agents.application.routine_update import (
    execute_routine_update,
    prepare_routine_update,
)
from src.domains.agents.application.routine_update_schemas import RoutineUpdateRequest
from src.domains.agents.drafts.card_spec import Row
from src.domains.agents.tools.application_routine_tools import (
    create_lia_routine_tool,
    update_lia_routine_tool,
)
from src.domains.conversations.models import Conversation
from src.domains.scheduled_actions.errors import DISCUSSION_AMBIGUOUS, RoutineDiscussionRefused
from src.domains.scheduled_actions.models import ScheduledAction
from src.domains.scheduled_actions.schemas import ScheduledActionCreate
from src.domains.scheduled_actions.service import ScheduledActionService
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from tests.helpers.runtime_context import installed_runtime_context, make_tool_runtime

pytestmark = pytest.mark.integration

EVERY_MORNING = RecurrenceSpec(
    freq="daily",
    times=DailyTimes(mode="at", at=(TimeOfDay(hour=9, minute=0),)),
    anchor_date=date(2026, 9, 1),
)


@pytest.fixture(autouse=True)
def _application_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "application_tools_enabled", True)


async def _annex(session: AsyncSession, owner: UUID, title: str) -> UUID:
    identity = uuid4()
    session.add(
        Conversation(
            id=identity,
            runtime_id=uuid4(),
            user_id=owner,
            kind=ConversationKind.SECONDARY,
            revision=0,
            title=title,
            message_count=0,
            total_tokens=0,
        )
    )
    await session.flush()
    return identity


def _request(**target: object) -> RoutineCreateRequest:
    return RoutineCreateRequest.model_validate(
        {
            "title": "Veille",
            "action_prompt": "Résume l'actualité",
            "recurrence": EVERY_MORNING.model_dump(mode="json"),
            **target,
        }
    )


def _said(content: object) -> dict[str, str]:
    preview = render_application_preview(
        content, DRAFT_PREVIEW_LABELS["fr"], lambda value: value or ""
    )
    return {line.label: line.value for line in preview if isinstance(line, Row)}


async def test_a_name_one_discussion_bears_is_frozen_as_that_discussion(
    async_session: AsyncSession, test_user: User
) -> None:
    annex = await _annex(async_session, test_user.id, "Veille")
    content = await prepare_routine_creation(
        async_session,
        test_user.id,
        _request(target_conversation_title="Veille"),
        command_id=uuid4(),
    )
    frozen = content.intent["routine_to_create"]["configuration"]
    assert (frozen["target_conversation_id"], frozen["target_conversation_title"]) == (
        str(annex),
        "Veille",
    )
    assert _said(content.model_dump(mode="json"))["Discussion"] == "Veille"

    receipt = PreferenceWriteReceipt()
    await execute_routine_creation(async_session, test_user.id, content, receipt)
    created = await async_session.get(ScheduledAction, content.command_id)
    assert created is not None
    assert (created.target_conversation_id, created.target_conversation_title) == (annex, "Veille")


async def test_a_name_several_discussions_bear_is_asked_back_before_any_card(
    async_session: AsyncSession, test_user: User
) -> None:
    await _annex(async_session, test_user.id, "Projet")
    await _annex(async_session, test_user.id, "Projet")
    with pytest.raises(RoutineDiscussionRefused) as refused:
        await prepare_routine_creation(
            async_session, test_user.id, _request(target_conversation_title="Projet")
        )
    assert refused.value.code == DISCUSSION_AMBIGUOUS


async def test_the_assistant_is_told_why_a_discussion_is_refused_never_left_to_crash(
    async_session: AsyncSession, test_user: User
) -> None:
    # The refusal is an API exception: neither a ValueError nor a domain one,
    # it would escape every other handler of the tools.
    await _annex(async_session, test_user.id, "Projet")
    await _annex(async_session, test_user.id, "Projet")
    gone = await _annex(async_session, test_user.id, "Ancienne")
    row = await ScheduledActionService(async_session).create(
        test_user.id,
        ScheduledActionCreate(title="Veille", action_prompt="Résume", recurrence=EVERY_MORNING),
        "Europe/Paris",
    )
    conversation = await async_session.get(Conversation, gone)
    assert conversation is not None
    conversation.deleted_at = datetime.now(UTC)
    await async_session.commit()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    runtime = make_tool_runtime(user_id=test_user.id, store=InMemoryStore())
    with (
        installed_runtime_context(user_id=test_user.id, language="fr"),
        patch("src.domains.agents.tools.application_routine_tools.get_db_context", session),
    ):
        ambiguous = await create_lia_routine_tool.coroutine(
            configuration=_request(target_conversation_title="Projet"), runtime=runtime
        )
        deleted = await update_lia_routine_tool.coroutine(
            change={"routine_id": str(row.id), "changes": {"target_conversation_id": str(gone)}},
            runtime=runtime,
        )

    assert (ambiguous.success, ambiguous.error_code) == (False, "DISAMBIGUATION_REQUIRED")
    assert (deleted.success, deleted.error_code) == (False, "NOT_FOUND")
    assert "Projet" not in str(ambiguous.message) and "Ancienne" not in str(deleted.message)


async def test_an_edit_naming_an_existing_discussion_is_confirmed_as_it_was_shown(
    async_session: AsyncSession, test_user: User
) -> None:
    # The write resolves a name to the discussion bearing it: frozen unresolved,
    # the confirmation compared a name to an identity and refused it as stale.
    annex = await _annex(async_session, test_user.id, "Veille")
    row = await ScheduledActionService(async_session).create(
        test_user.id,
        ScheduledActionCreate(title="Veille", action_prompt="Résume", recurrence=EVERY_MORNING),
        "Europe/Paris",
    )
    await async_session.commit()
    content = await prepare_routine_update(
        async_session,
        test_user.id,
        RoutineUpdateRequest.model_validate(
            {"routine_id": str(row.id), "changes": {"target_conversation_title": "Veille"}}
        ),
    )
    assert _said(content.model_dump(mode="json"))["Discussion"] == "Principale → Veille"

    receipt = PreferenceWriteReceipt()
    await execute_routine_update(async_session, test_user.id, content, receipt)

    assert receipt.committed and not receipt.no_op
    assert (row.target_conversation_id, row.target_conversation_title) == (annex, "Veille")


async def test_a_routine_of_a_side_discussion_is_brought_back_to_main_once_confirmed(
    async_session: AsyncSession, test_user: User
) -> None:
    # The confirmation compares the stored configuration, the discussion's identity included.
    annex = await _annex(async_session, test_user.id, "Veille")
    row = await ScheduledActionService(async_session).create(
        test_user.id,
        ScheduledActionCreate(
            title="Veille",
            action_prompt="Résume",
            recurrence=EVERY_MORNING,
            target_conversation_id=annex,
        ),
        "Europe/Paris",
    )
    await async_session.commit()
    content = await prepare_routine_update(
        async_session,
        test_user.id,
        RoutineUpdateRequest.model_validate(
            {
                "routine_id": str(row.id),
                "changes": {"target_conversation_id": None, "target_conversation_title": None},
            }
        ),
    )
    assert _said(content.model_dump(mode="json"))["Discussion"] == "Veille → Principale"

    receipt = PreferenceWriteReceipt()
    await execute_routine_update(async_session, test_user.id, content, receipt)

    assert receipt.committed
    assert (row.target_conversation_id, row.target_conversation_title) == (None, None)


async def test_a_manual_run_is_proposed_without_the_discussion_of_its_scheduled_runs(
    async_session: AsyncSession, test_user: User
) -> None:
    # Asked in the chat, it runs where it is asked (the person's decision, 2026-12-18).
    annex = await _annex(async_session, test_user.id, "Veille")
    row = await ScheduledActionService(async_session).create(
        test_user.id,
        ScheduledActionCreate(
            title="Veille",
            action_prompt="Résume",
            recurrence=EVERY_MORNING,
            target_conversation_id=annex,
        ),
        "Europe/Paris",
    )
    await async_session.commit()
    content = await prepare_routine_launch(
        async_session, test_user.id, RoutineRunRequest(routine_id=row.id)
    )
    said = _said(content.model_dump(mode="json"))
    assert said["Nom"] == "Veille" and "Discussion" not in said
