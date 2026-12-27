"""A built-in lane of the workboard from the chat, against a real server (ADR-276, 2026-12-24).

What a stubbed service cannot prove, and what is checked here on the real path
(tool, confirmation card, confirmed executor, row):

- a ticket the assistant files « in bugs » is, once confirmed, held by the
  administration, followed by its author, and remembers the turn that asked
  for it — and passes the executor's own field-by-field verification;
- the card a person confirms says the lane, and that administrators will read
  the ticket;
- a revised proposal is still the proposal of the turn that first asked;
- naming a holder for such a ticket proposes nothing, by the board's stable
  code;
- an existing ticket enters a lane and leaves it through the update tool;
- the readers narrow to a lane and count it exactly, and name the author of
  each ticket to an administrator alone.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.field_names import FIELD_METADATA, FIELD_RUN_ID
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.application.draft_editing import rebuild_application_draft
from src.domains.agents.application.draft_execution import execute_application_action_draft
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.workboard_read import read_workboard_ui
from src.domains.agents.application.workboard_read_schemas import WorkboardUIQuery
from src.domains.agents.services import draft_executor
from src.domains.agents.tools import workboard_tools
from src.domains.users.models import User
from src.domains.workboard.constants import AssigneeKind, WorkboardError
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.schemas import TicketCreate
from src.domains.workboard.service import WorkboardService
from tests.helpers.runtime_context import make_tool_runtime
from tests.integration.application_runtime_context import installed_runtime_context

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("agent_registry")]

THREAD = "workboard-feedback-lane"
RUN = "run-of-the-turn-that-asked"


@pytest.fixture(autouse=True)
def board_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "workboard_enabled", True)


@pytest.fixture
def sessions(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every door the tools and the confirmed executor open leads to the test session."""

    @asynccontextmanager
    async def committing() -> AsyncIterator[AsyncSession]:
        try:
            yield async_session
            await async_session.commit()
        except BaseException:
            await async_session.rollback()
            raise

    @asynccontextmanager
    async def reading() -> AsyncIterator[AsyncSession]:
        yield async_session

    for module in (
        "command_service",
        "draft_execution",
        "workboard_create_editing",
        "workboard_update_editing",
    ):
        monkeypatch.setattr(f"src.domains.agents.application.{module}.get_db_context", committing)
    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", committing)
    for tool in ("workboard_creation_tool", "workboard_update_tool"):
        monkeypatch.setattr(f"src.domains.agents.tools.{tool}.get_db_context", committing)
        monkeypatch.setattr(
            f"src.domains.agents.tools.{tool}.get_user_preferences",
            AsyncMock(return_value=("Europe/Paris", "fr", "fr-FR")),
        )
    monkeypatch.setattr(workboard_tools, "get_db_context", reading)


def _runtime(user_id: Any, *, run_id: str | None = RUN) -> Any:
    """A tool's runtime inside a turn, its config naming the run as the graph's does."""
    runtime = make_tool_runtime(user_id=user_id, store=InMemoryStore())
    if run_id is not None:
        runtime.config[FIELD_METADATA] = {FIELD_RUN_ID: run_id}
    return runtime


def _draft(proposal: Any) -> tuple[str, ApplicationActionDraftContent]:
    assert proposal.success and proposal.metadata["requires_confirmation"], proposal.model_dump()
    item = next(iter(proposal.registry_updates.values()))
    return item.id, ApplicationActionDraftContent.model_validate(item.payload["content"])


async def _confirm(draft_id: str, draft: ApplicationActionDraftContent) -> None:
    """Confirm a proposal the way the chat does."""
    with patch.dict(draft_executor.EXECUTOR_REGISTRY):
        draft_executor.register_executor("application_action", execute_application_action_draft)
        result = await draft_executor._execute_confirmed_draft(
            {
                "draft_id": draft_id,
                "draft_type": "application_action",
                "draft_content": draft.model_dump(mode="json"),
            },
            {"configurable": {"thread_id": THREAD}},
            THREAD,
            "fr",
        )
    assert result.success, result.to_agent_result()


def _card(draft: ApplicationActionDraftContent, language: str = "fr") -> str:
    return str(
        render_application_preview(
            draft.model_dump(mode="json"),
            get_draft_preview_labels(language),
            lambda value: value or "",
        )
    )


async def _ticket(session: AsyncSession, actor: User, **fields: Any) -> WorkboardTicket:
    ticket = await WorkboardService(session).create(actor, TicketCreate(**fields))
    await session.commit()
    return ticket


async def _account(session: AsyncSession, name: str, *, administrator: bool = False) -> User:
    account = User(
        id=uuid4(),
        email=f"{name.lower().replace(' ', '.')}-{uuid4()}@example.test",
        full_name=name,
        is_active=True,
        is_superuser=administrator,
    )
    session.add(account)
    await session.commit()
    return account


async def _stored(session: AsyncSession, owner: Any) -> WorkboardTicket:
    row = await session.scalar(
        select(WorkboardTicket)
        .where(WorkboardTicket.owner_user_id == owner)
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return row


def _turn(owner: Any) -> Any:
    """The turn a tool runs in: the real runtime context, with its collector."""
    return installed_runtime_context(
        user_id=owner, deps=object(), side_channel_queue=asyncio.Queue()
    )


class TestFilingFeedbackFromTheChat:
    @pytest.mark.parametrize("lane", ["ideas", "bugs"])
    async def test_a_ticket_filed_in_a_lane_is_held_by_the_administration_and_remembers_its_turn(
        self, async_session: AsyncSession, test_user: User, sessions: None, lane: str
    ) -> None:
        owner = test_user.id
        with _turn(owner):
            proposal = await workboard_tools.create_ticket_tool.coroutine(
                title="Le rappel n'a pas sonné", lane=lane, runtime=_runtime(owner)
            )
            draft_id, draft = _draft(proposal)
            assert await async_session.scalar(select(func.count(WorkboardTicket.id))) == 0
            await _confirm(draft_id, draft)

        row = await _stored(async_session, owner)
        assert row.feedback_lane == lane and row.category_id is None
        assert (row.assignee_kind, row.assignee_user_id) == (AssigneeKind.ADMIN.value, None)
        # Whoever files feedback is told what becomes of it.
        assert row.follow_owner is True
        assert row.created_run_id == RUN

    async def test_the_card_says_the_lane_and_who_will_read_the_ticket(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        owner = test_user.id
        with _turn(owner):
            _, draft = _draft(
                await workboard_tools.create_ticket_tool.coroutine(
                    title="Le rappel n'a pas sonné", lane="bugs", runtime=_runtime(owner)
                )
            )

        card = _card(draft)
        assert "Couloir" in card and "Bugs" in card
        assert "administrat" in card.lower()
        # A register key is nothing a person approves: the card never shows it.
        assert RUN not in card and RUN not in str(draft.before) + str(draft.after)

    async def test_an_ordinary_tickets_card_says_none_of_it(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        owner = test_user.id
        with _turn(owner):
            draft_id, draft = _draft(
                await workboard_tools.create_ticket_tool.coroutine(
                    title="Courses", runtime=_runtime(owner)
                )
            )
            card = _card(draft)
            await _confirm(draft_id, draft)

        assert "Couloir" not in card and "administrat" not in card.lower()
        row = await _stored(async_session, owner)
        assert (row.feedback_lane, row.assignee_kind) == (None, AssigneeKind.HUMAN.value)
        # An ordinary ticket asked in a turn remembers that turn all the same.
        assert row.created_run_id == RUN

    async def test_a_ticket_asked_outside_any_run_names_none(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        owner = test_user.id
        with _turn(owner):
            draft_id, draft = _draft(
                await workboard_tools.create_ticket_tool.coroutine(
                    title="x", lane="ideas", runtime=_runtime(owner, run_id=None)
                )
            )
            await _confirm(draft_id, draft)

        assert (await _stored(async_session, owner)).created_run_id is None

    async def test_a_revised_proposal_is_still_the_one_of_the_turn_that_asked(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        owner = test_user.id
        with _turn(owner):
            draft_id, draft = _draft(
                await workboard_tools.create_ticket_tool.coroutine(
                    title="Idée", lane="ideas", runtime=_runtime(owner)
                )
            )
            revised = ApplicationActionDraftContent.model_validate(
                await rebuild_application_draft(
                    draft.model_dump(mode="json"),
                    {"intent": {"title": "Idée précisée", "feedback_lane": "bugs"}},
                )
            )
            assert revised.command_id == draft.command_id
            await _confirm(draft_id, revised)

        row = await _stored(async_session, owner)
        assert (row.title, row.feedback_lane) == ("Idée précisée", "bugs")
        assert row.created_run_id == RUN

    @pytest.mark.parametrize("holder", [{"assignee": "lia"}])
    async def test_naming_a_holder_for_it_proposes_nothing(
        self, async_session: AsyncSession, test_user: User, sessions: None, holder: dict[str, str]
    ) -> None:
        owner = test_user.id
        with _turn(owner):
            result = await workboard_tools.create_ticket_tool.coroutine(
                title="x", lane="bugs", runtime=_runtime(owner), **holder
            )

        assert result.success is False and not result.registry_updates
        assert result.metadata["workboard_error"] == WorkboardError.LANE_HOLDER_FIXED.value
        assert await WorkboardService(async_session).repo.count_owned(owner) == 0

    async def test_a_lane_off_the_list_proposes_nothing(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        owner = test_user.id
        with _turn(owner):
            result = await workboard_tools.create_ticket_tool.coroutine(
                title="x", lane="praise", runtime=_runtime(owner)
            )

        assert result.success is False and result.error_code == "INVALID_INPUT"
        assert await WorkboardService(async_session).repo.count_owned(owner) == 0

    async def test_an_existing_ticket_enters_a_lane_then_leaves_it(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        owner = test_user.id
        identity = (await _ticket(async_session, test_user, title="Report me")).id
        with _turn(owner):
            entering = _draft(
                await workboard_tools.update_ticket_tool.coroutine(
                    ticket="Report me", lane="bugs", runtime=_runtime(owner)
                )
            )
            assert "administrat" in _card(entering[1]).lower()
            await _confirm(*entering)
            stored = await async_session.get(WorkboardTicket, identity, populate_existing=True)
            assert stored is not None
            assert (stored.feedback_lane, stored.assignee_kind) == ("bugs", "admin")

            await _confirm(
                *_draft(
                    await workboard_tools.update_ticket_tool.coroutine(
                        ticket="Report me", clear_category=True, runtime=_runtime(owner)
                    )
                )
            )

        stored = await async_session.get(WorkboardTicket, identity, populate_existing=True)
        assert stored is not None
        # Out of the lane, the ticket is its owner's again.
        assert (stored.feedback_lane, stored.assignee_kind, stored.assignee_user_id) == (
            None,
            AssigneeKind.HUMAN.value,
            None,
        )


class TestReadingALaneFromTheChat:
    async def test_a_listing_narrows_to_a_lane_and_the_lanes_are_counted_exactly(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        owner = test_user.id
        await _ticket(async_session, test_user, title="Plain")
        await _ticket(async_session, test_user, title="Bug one", feedback_lane="bugs")
        await _ticket(async_session, test_user, title="Bug two", feedback_lane="bugs")
        await _ticket(async_session, test_user, title="Idea", feedback_lane="ideas")
        with _turn(owner):
            listed = await workboard_tools.list_tickets_tool.coroutine(
                lane="bugs", runtime=_runtime(owner)
            )
            counted = await workboard_tools.list_ticket_categories_tool.coroutine(
                runtime=_runtime(owner)
            )

        tickets = listed.structured_data["tickets"]
        assert listed.structured_data["total"] == 2
        assert {ticket["title"] for ticket in tickets} == {"Bug one", "Bug two"}
        assert {(ticket["lane"], ticket["assignee_kind"]) for ticket in tickets} == {
            ("bugs", "admin")
        }
        # The author reads their own tickets: nobody is named to them.
        assert {ticket["filed_by"] for ticket in tickets} == {None}
        assert counted.structured_data["built_in_lanes"] == [
            {"lane": "ideas", "tickets": 1},
            {"lane": "bugs", "tickets": 2},
        ]
        assert counted.structured_data["unfiled_tickets"] == 1

    async def test_an_administrator_reads_every_accounts_tickets_each_with_its_author(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        author = await _account(async_session, "Marie Curie")
        admin = await _account(async_session, "Ada Admin", administrator=True)
        admin_id, author_id = admin.id, author.id
        theirs = (await _ticket(async_session, author, title="Their bug", feedback_lane="bugs")).id
        await _ticket(async_session, admin, title="My bug", feedback_lane="bugs")
        await _ticket(async_session, author, title="Their own business")

        with _turn(admin_id):
            listed = await workboard_tools.list_tickets_tool.coroutine(
                lane="bugs", runtime=_runtime(admin_id)
            )
            read = await workboard_tools.get_ticket_tool.coroutine(
                ticket=str(theirs), runtime=_runtime(admin_id)
            )
            page = await read_workboard_ui(
                async_session,
                admin_id,
                WorkboardUIQuery(section="board", feedback_lanes=("bugs",)),
            )

        said = {ticket["title"]: ticket["filed_by"] for ticket in listed.structured_data["tickets"]}
        assert said == {"Their bug": "Marie Curie", "My bug": None}
        assert read.structured_data["ticket"]["filed_by"] == "Marie Curie"
        # The application's own read of the board narrows and names the same way.
        assert {row.title for row in page.tickets} == {"Their bug", "My bug"}
        assert page.authors == {author_id: "Marie Curie"}

    async def test_an_account_that_administers_nothing_reads_its_own_alone(
        self, async_session: AsyncSession, test_user: User, sessions: None
    ) -> None:
        author = await _account(async_session, "Marie Curie")
        await _ticket(async_session, author, title="Their bug", feedback_lane="bugs")
        await _ticket(async_session, test_user, title="My bug", feedback_lane="bugs")
        owner = test_user.id
        with _turn(owner):
            listed = await workboard_tools.list_tickets_tool.coroutine(
                lane="bugs", runtime=_runtime(owner)
            )
            page = await read_workboard_ui(
                async_session, owner, WorkboardUIQuery(section="board", feedback_lanes=("bugs",))
            )

        assert [ticket["title"] for ticket in listed.structured_data["tickets"]] == ["My bug"]
        assert [row.title for row in page.tickets] == ["My bug"] and page.authors == {}
