"""« Put it in my own calendar instead », from the card's preparation to the provider's call.

Played whole, as a person lives it: the creation tool reads the account's calendars, the
REAL dispatch node shows the card, a correction names another calendar, the card comes back,
and what is confirmed is created there. The provider's listing is read once for all of it
(ADR-414), and the checkpointer between the steps is a real one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from src.core.i18n_hitl import HitlMessages
from src.domains.agents.constants import NODE_DRAFT_CRITIQUE
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.hitl_dispatch_node import hitl_dispatch_node
from src.domains.agents.nodes.routing import route_from_hitl_dispatch
from src.domains.agents.orchestration.step_results import drafts_of, pending_draft_infos
from src.domains.agents.services.hitl.draft_modifier import DraftModificationService
from src.domains.agents.services.hitl.interactions.draft_critique import DraftCritiqueInteraction
from src.domains.agents.tools.calendar_draft_execution import execute_event_draft
from src.domains.agents.tools.calendar_tools import CreateEventDraftTool
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit

_CALENDARS = [
    {"id": "family@group.example.com", "summary": "Family", "accessRole": "writer"},
    {"id": "me@example.com", "summary": "me@example.com", "primary": True, "accessRole": "owner"},
    {"id": "holidays@group.example.com", "summary": "Holidays", "accessRole": "reader"},
]


@pytest.fixture
def client() -> GoogleCalendarClient:
    account = GoogleCalendarClient(
        uuid4(),
        ConnectorCredentials(
            access_token="synthetic",
            refresh_token="unused",
            account_binding="synthetic-account",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
        MagicMock(),
    )
    account.list_calendars = AsyncMock(  # type: ignore[method-assign]
        return_value={"items": _CALENDARS, "truncated": False}
    )
    account.create_event = AsyncMock(return_value={"id": "created"})  # type: ignore[method-assign]
    return account


async def _prepared(client: GoogleCalendarClient, **asked: Any) -> dict[str, Any]:
    """The pending draft the creation tool hands the engine, as it enters the state."""
    tool = CreateEventDraftTool()
    with (
        patch(
            "src.domains.agents.calendar.draft_target.configured_owner_container",
            AsyncMock(return_value="Family"),
        ),
        patch(
            "src.domains.agents.tools.calendar_tools.resolve_recipients_to_emails",
            AsyncMock(return_value=[]),
        ),
    ):
        raw = await tool.execute_api_call(
            client,
            client.user_id,
            **{
                "summary": "Dentist",
                "start_datetime": "2027-01-04T09:00:00",
                "end_datetime": "2027-01-04T10:00:00",
                "timezone": "America/New_York",
                **asked,
            },
        )
    output = tool.format_registry_response(raw)
    (draft,) = pending_draft_infos(drafts_of(output, "create_event_tool", "step_1"))
    return draft.model_dump()


class _Turn:
    """The card on screen, and the answers a person gives it."""

    def __init__(
        self,
        draft: dict[str, Any],
        model_answer: dict[str, Any],
        *,
        others: Sequence[dict[str, Any]] = (),
        grouped: bool = False,
    ) -> None:
        graph = StateGraph(MessagesState)
        graph.add_node(NODE_DRAFT_CRITIQUE, hitl_dispatch_node)
        graph.add_node("initiative", lambda state: {})
        graph.add_edge(START, NODE_DRAFT_CRITIQUE)
        graph.add_conditional_edges(
            NODE_DRAFT_CRITIQUE,
            route_from_hitl_dispatch,
            {NODE_DRAFT_CRITIQUE: NODE_DRAFT_CRITIQUE, "initiative": "initiative"},
        )
        graph.add_edge("initiative", END)
        self._graph = graph.compile(checkpointer=InMemorySaver())
        self._config: Any = {"configurable": {"thread_id": str(uuid4())}}
        self._start = {
            "messages": [],
            "pending_draft_critique": draft,
            "pending_drafts_queue": list(others),
            "pending_drafts_grouped": grouped,
            "user_language": "fr",
        }
        self.model = MagicMock(
            ainvoke=AsyncMock(return_value=MagicMock(text=json.dumps(model_answer)))
        )

    async def shown(self) -> dict[str, Any]:
        """The first card."""
        return _request(await self._graph.ainvoke(self._start, self._config))

    async def answered(self, action: str, **decision: str) -> dict[str, Any]:
        """The card that comes after an answer which is no correction."""
        answer = Command(resume={"action": action, **decision})
        return _request(await self._graph.ainvoke(answer, self._config))

    async def corrected(self, instructions: str) -> dict[str, Any]:
        """The card that comes back once a correction was asked of it."""
        with patch(
            "src.domains.agents.services.hitl.draft_modifier.get_llm", return_value=self.model
        ):
            service = DraftModificationService()
        with patch(
            "src.domains.agents.services.hitl.draft_modifier.get_draft_modification_service",
            return_value=service,
        ):
            return await self.answered("edit", modification_instructions=instructions)

    async def confirmed(self) -> dict[str, Any]:
        """What a « yes » hands the executor."""
        settled = await self._graph.ainvoke(Command(resume={"action": "confirm"}), self._config)
        content: dict[str, Any] = settled["draft_action_result"]["draft_content"]
        return content

    @property
    def prompt(self) -> str:
        """What the model that rewrites the draft was asked."""
        return str(self.model.ainvoke.await_args.args[0][0]["content"])


def _request(result: dict[str, Any]) -> dict[str, Any]:
    request: dict[str, Any] = result["__interrupt__"][0].value["action_requests"][0]
    return request


async def _created(client: GoogleCalendarClient, content: dict[str, Any]) -> str:
    """The calendar the confirmed event was really created in."""
    with patch(
        "src.domains.connectors.provider_resolver.resolve_client_for_category",
        AsyncMock(return_value=(client, client.connector_type)),
    ):
        result = await execute_event_draft(content, client.user_id, object())
    assert result["success"] is True
    created = client.create_event.await_args  # type: ignore[attr-defined]
    return str(created.kwargs["calendar_id"])


def _to_the_eye(text: str) -> str:
    """A no-break space is a space to whoever reads it."""
    return text.replace("\u00a0", " ")


async def _question(request: dict[str, Any]) -> str:
    """What the person reads: the card, the question under it, and what is said above it.

    The chat's card is HTML: its words alone, as the eye reads them.
    """

    async def model(**_asked: Any) -> Any:
        yield "On le crée ?"

    interaction = DraftCritiqueInteraction(question_generator=AsyncMock())
    with patch.object(interaction, "_generate_critique_via_llm", model):
        streamed = [token async for token in interaction.generate_question_stream(request, "fr")]
    return _to_the_eye(re.sub(r"<[^>]+>", "", "".join(streamed)))


async def test_the_card_says_where_the_event_goes(client: GoogleCalendarClient) -> None:
    """The settings' calendar is shared with other people: nobody could see it was that one."""
    turn = _Turn(await _prepared(client), {})

    assert "Agenda : Family" in await _question(await turn.shown())


async def test_a_correction_that_names_another_calendar_creates_the_event_there(
    client: GoogleCalendarClient,
) -> None:
    turn = _Turn(
        await _prepared(client),
        {
            "start_datetime": "2027-01-04T15:00:00",
            "end_datetime": "2027-01-04T16:00:00",
            "calendar": "me@example.com",
        },
    )
    before = await turn.shown()
    assert before["draft_content"]["calendar_id"] == "family@group.example.com"

    after = await turn.corrected("plutôt à 15 h, et dans mon agenda personnel")

    assert after["draft_content"]["start_datetime"] == "2027-01-04T15:00:00"
    assert after["draft_content"]["calendar_name"] == "me@example.com"
    assert "edit_notice" not in after, "the card shows it: there is nothing to add"
    assert '"Family"' in turn.prompt and '"me@example.com"' in turn.prompt
    assert "Holidays" not in turn.prompt, "a calendar it could only read is not offered"

    assert await _created(client, await turn.confirmed()) == "me@example.com"
    assert client.list_calendars.await_count == 1  # type: ignore[attr-defined]


async def test_a_calendar_nobody_knows_is_said_above_the_card_and_the_rest_applied(
    client: GoogleCalendarClient,
) -> None:
    turn = _Turn(
        await _prepared(client),
        {"start_datetime": "2027-01-04T15:00:00", "calendar": "Tennis"},
    )
    await turn.shown()

    after = await turn.corrected("à 15 h dans l'agenda Tennis")

    assert after["draft_content"]["start_datetime"] == "2027-01-04T15:00:00"
    assert after["draft_content"]["calendar_id"] == "family@group.example.com"
    read = await _question(after)
    assert read.index("« Tennis »") < read.index("Dentist"), "said before the card it is about"
    assert "On le crée ?" in read, "the question still follows"
    assert await _created(client, await turn.confirmed()) == "family@group.example.com"


async def test_a_correction_that_only_names_an_unknown_calendar_gets_the_sentence_alone(
    client: GoogleCalendarClient,
) -> None:
    turn = _Turn(await _prepared(client), {"calendar": "Tennis"})
    shown = await turn.shown()

    after = await turn.corrected("dans l'agenda Tennis")

    assert after["draft_content"] == shown["draft_content"]
    assert "«\u00a0Tennis\u00a0»" in after["clarification_question"]


async def test_what_was_said_of_a_correction_dies_with_the_next_one(
    client: GoogleCalendarClient,
) -> None:
    turn = _Turn(
        await _prepared(client), {"start_datetime": "2027-01-04T15:00:00", "calendar": "Tennis"}
    )
    await turn.shown()
    assert "edit_notice" in await turn.corrected("à 15 h dans l'agenda Tennis")
    turn.model.ainvoke.return_value = MagicMock(text='{"summary": "Dentist (urgent)"}')

    after = await turn.corrected("ajoute « urgent » au titre")

    assert after["draft_content"]["summary"] == "Dentist (urgent)"
    assert "edit_notice" not in after


async def test_what_was_said_is_not_repeated_by_a_card_that_comes_back_for_another_reason(
    client: GoogleCalendarClient,
) -> None:
    turn = _Turn(
        await _prepared(client), {"start_datetime": "2027-01-04T15:00:00", "calendar": "Tennis"}
    )
    await turn.shown()
    assert "edit_notice" in await turn.corrected("à 15 h dans l'agenda Tennis")

    assert "edit_notice" not in await turn.answered("replan")


async def test_a_second_correction_still_knows_the_calendars(client: GoogleCalendarClient) -> None:
    """What a card can go in outlives the edits: it is read once, not once per correction."""
    turn = _Turn(await _prepared(client), {"summary": "Dentist (urgent)"})
    await turn.shown()
    await turn.corrected("ajoute « urgent » au titre")
    turn.model.ainvoke.return_value = MagicMock(text='{"calendar": "me@example.com"}')

    await turn.corrected("et dans mon agenda personnel")

    assert await _created(client, await turn.confirmed()) == "me@example.com"
    assert client.list_calendars.await_count == 1  # type: ignore[attr-defined]


async def test_the_calendars_are_never_part_of_what_is_approved_or_published(
    client: GoogleCalendarClient,
) -> None:
    """A draft's content is what its digest covers and what the page receives."""
    turn = _Turn(await _prepared(client), {})

    request = await turn.shown()

    assert "Holidays" not in json.dumps(request)
    assert "destinations" not in request and "destinations" not in request["draft_content"]


@pytest.mark.parametrize(
    ("grouped", "listed_under"), [(True, "batch_drafts"), (False, "sequence_drafts")]
)
async def test_nor_when_several_events_are_asked_together(
    client: GoogleCalendarClient, grouped: bool, listed_under: str
) -> None:
    """What lists the other drafts is their pending entries, as the state holds them."""
    first, second = [await _prepared(client, summary=name) for name in ("Dentist", "Vet")]

    request = await _Turn(first, {}, others=[second], grouped=grouped).shown()

    assert len(request[listed_under]) == 2
    assert "destinations" not in json.dumps(request)


async def test_each_event_of_a_sequence_keeps_its_own_calendars(
    client: GoogleCalendarClient,
) -> None:
    first, second = [await _prepared(client, summary=name) for name in ("Dentist", "Vet")]
    turn = _Turn(first, {"calendar": "me@example.com"}, others=[second])
    await turn.shown()
    assert (await turn.answered("confirm"))["draft_content"]["summary"] == "Vet"

    after = await turn.corrected("celui-ci dans mon agenda personnel")

    assert after["draft_content"]["calendar_id"] == "me@example.com"


async def test_a_lot_answered_whole_is_never_split_between_two_calendars(
    client: GoogleCalendarClient,
) -> None:
    """An edit reaches the first event of a lot alone, and the lot's list names no calendar."""
    first, second = [await _prepared(client, summary=name) for name in ("Dentist", "Vet")]
    corrected = {"start_datetime": "2027-01-04T15:00:00", "calendar": "me@example.com"}
    turn = _Turn(first, corrected, others=[second], grouped=True)
    await turn.shown()

    after = await turn.corrected("à 15 h, dans mon agenda personnel")

    assert [entry["draft_content"]["calendar_id"] for entry in after["batch_drafts"]] == [
        "family@group.example.com"
    ] * 2
    assert "me@example.com" not in turn.prompt, "a calendar no event may go to is not offered"
    read = await _question(after)
    said = _to_the_eye(HitlMessages.get_draft_calendar_fixed("fr"))
    assert read.index(said) < read.index("Dentist")


async def test_an_event_that_exists_stays_in_its_calendar_and_the_person_is_told(
    client: GoogleCalendarClient,
) -> None:
    update = {
        "draft_id": "draft-1",
        "draft_type": "event_update",
        "draft_content": {"event_id": "e1", "calendar_id": "me@example.com", "summary": "Dentist"},
        "draft_summary": "",
        "registry_ids": ["draft-1"],
    }
    turn = _Turn(update, {"summary": "Dentist (urgent)", "calendar": "Family"})
    await turn.shown()

    after = await turn.corrected("ajoute « urgent » et passe-le dans l'agenda Family")

    assert after["draft_content"] == {**update["draft_content"], "summary": "Dentist (urgent)"}
    assert after["edit_notice"] == HitlMessages.get_draft_calendar_stays("fr")
    assert "cannot be changed here" in turn.prompt


async def test_a_calendar_nobody_can_write_in_is_refused_before_any_card(
    client: GoogleCalendarClient,
) -> None:
    """It used to be confirmed, then refused by the provider."""
    with pytest.raises(ToolValidationError) as refused:
        await _prepared(client, calendar_id="Holidays")

    assert refused.value.field == "calendar_id"
