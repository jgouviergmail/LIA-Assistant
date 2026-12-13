"""An edit asked of a card: the modifier runs once, and what it could not do is SAID.

The REAL ``hitl_dispatch_node`` in a compiled mini-graph, as a person lives it: the card, an
instruction, the card again. Three ends an edit used to have in silence, or by cancelling
the card, now leave it in place under a sentence of the person's language (ADR-132,
2026-12-10):

- the draft cannot hold the edit (too long, a text that reads as a secret, a result its own
  tool refuses) — the card is the one the person saw, and confirming it runs THAT content;
- the edit changed nothing — the sentence names what this card lets them change;
- (unchanged) the modifier itself failed — the card is cancelled, as before.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_hitl import HitlMessages
from src.domains.agents.constants import (
    DEFAULT_CONTACT_NAME,
    NODE_DRAFT_CRITIQUE,
    PEOPLE_API_FIELD_DISPLAY_NAME,
    PEOPLE_API_FIELD_EMAIL_ADDRESSES,
    PEOPLE_API_FIELD_NAMES,
    PEOPLE_API_FIELD_VALUE,
    REGISTRY_TYPE_CONTACT,
)
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.draft_edit import edited
from src.domains.agents.nodes.draft_type_changes import DRAFT_TYPE_TO_TOOL
from src.domains.agents.nodes.hitl_dispatch_node import hitl_dispatch_node
from src.domains.agents.nodes.routing import route_from_hitl_dispatch
from src.domains.agents.orchestration.parallel_executor import PendingDraftInfo
from src.domains.agents.services.hitl.draft_edit_rules import (
    EDIT_CONTRACTS,
    DraftEditRefused,
    EditRefusal,
)

pytestmark = pytest.mark.unit

_SERVICE = "src.domains.agents.services.hitl.draft_modifier.get_draft_modification_service"
_SMS = {
    "recipients": [{"name": "Alice", "line": "+33612345678"}],
    "body": "Je serai là à 18 h.",
    "in_reply_to_id": None,
    "nonce": "ab" * 16,
    "user_language": "fr",
}


class _Modifier:
    """A modifier that answers as told: a refusal, an error, or the draft it returns."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls = 0

    async def modify(self, original_draft: dict[str, Any], **_asked: Any) -> dict[str, Any]:
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return {**original_draft, **self.answer}


def _draft(draft_type: str = "sms", content: dict[str, Any] | None = None) -> PendingDraftInfo:
    return PendingDraftInfo(
        draft_id="draft-1",
        draft_type=draft_type,
        draft_content=dict(_SMS if content is None else content),
        draft_summary="",
        registry_ids=[],
        tool_name="send_sms_tool",
        step_id="step_0",
    )


def _graph() -> Any:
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
    return graph.compile(checkpointer=InMemorySaver())


async def _edit(
    modifier: _Modifier, draft: PendingDraftInfo, thread: str
) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """Show the card, ask an edit of it; the graph, its config and what comes back."""
    graph, config = _graph(), {"configurable": {"thread_id": thread}}
    start = {
        "messages": [],
        "pending_draft_critique": draft.model_dump(),
        "pending_drafts_queue": [],
        "user_language": "fr",
    }
    with patch(_SERVICE, return_value=modifier):
        await graph.ainvoke(start, config)
        result = await graph.ainvoke(
            Command(resume={"action": "edit", "modification_instructions": "change-le"}), config
        )
    return graph, config, result


def _shown(result: dict[str, Any]) -> dict[str, Any]:
    interrupts = result.get("__interrupt__")
    assert interrupts, f"the card was expected again, got {sorted(result)}"
    request: dict[str, Any] = interrupts[0].value["action_requests"][0]
    return request


class TestAnEditTheDraftCannotHold:
    @pytest.mark.parametrize(
        ("refusal", "limit"),
        [
            (EditRefusal.TOO_LONG, 160),
            (EditRefusal.SECRET_LIKE, None),
            (EditRefusal.NOT_APPLIED, None),
        ],
    )
    async def test_the_card_stays_as_it_was_and_the_person_is_told_why(
        self, refusal: EditRefusal, limit: int | None
    ) -> None:
        modifier = _Modifier(DraftEditRefused(refusal, limit=limit))

        graph, config, result = await _edit(modifier, _draft(), f"t-refused-{refusal.value}")

        shown = _shown(result)
        assert shown["draft_content"] == _SMS, "nothing of the card changed"
        assert shown["clarification_question"] == HitlMessages.get_draft_edit_refused(
            refusal, "fr", limit=limit
        )
        assert modifier.calls == 1

        # Confirmed afterwards, it is the card the person saw that runs — never a rewrite.
        with patch(_SERVICE, return_value=modifier):
            settled = await graph.ainvoke(Command(resume={"action": "confirm"}), config)
        assert settled["draft_action_result"]["action"] == "confirm"
        assert settled["draft_action_result"]["draft_content"] == _SMS
        assert modifier.calls == 1, "a resume replays no edit"


class TestAnEditThatChangedNothing:
    async def test_the_person_is_told_what_this_card_lets_them_change(self) -> None:
        """« Send it to Paul instead » on an SMS card: only its words can change."""
        _graph_, _config, result = await _edit(_Modifier({}), _draft(), "t-nothing-sms")

        shown = _shown(result)
        assert shown["draft_content"] == _SMS
        assert shown["clarification_question"] == HitlMessages.get_draft_edit_changed_nothing(
            "sms", "fr"
        )

    async def test_a_card_with_no_list_of_its_own_says_it_in_general(self) -> None:
        event = {"summary": "Point", "start_datetime": "2026-12-11T10:00:00+01:00"}

        _graph_, _config, result = await _edit(
            _Modifier({}), _draft("event", event), "t-nothing-event"
        )

        assert _shown(result)["clarification_question"] == (
            HitlMessages.get_draft_edit_changed_nothing("event", "fr")
        )


class TestAnEditThatNamesNothing:
    async def test_the_card_comes_back_and_no_model_is_asked(self) -> None:
        """Unchanged: the classifier asks « what to change? » upstream; this is its net."""
        modifier = _Modifier({"body": "never asked"})
        graph, config = _graph(), {"configurable": {"thread_id": "t-no-instructions"}}
        start = {
            "messages": [],
            "pending_draft_critique": _draft().model_dump(),
            "pending_drafts_queue": [],
            "user_language": "fr",
        }
        with patch(_SERVICE, return_value=modifier):
            await graph.ainvoke(start, config)
            result = await graph.ainvoke(
                Command(resume={"action": "edit", "modification_instructions": ""}), config
            )

        assert _shown(result)["draft_content"] == _SMS
        assert modifier.calls == 0


class TestAnEditThatWentThrough:
    async def test_the_new_card_comes_back_without_a_word(self) -> None:
        modifier = _Modifier({"body": "Je serai là à 18 h 30."})

        _graph_, _config, result = await _edit(modifier, _draft(), "t-applied")

        shown = _shown(result)
        assert shown["draft_content"]["body"] == "Je serai là à 18 h 30."
        assert "clarification_question" not in shown

    async def test_a_modifier_that_fails_still_cancels_the_card(self) -> None:
        """Unchanged: an error is no refusal — nothing says the card can be kept."""
        _graph_, _config, result = await _edit(
            _Modifier(RuntimeError("model away")), _draft(), "t-failed"
        )

        assert result["draft_action_result"]["action"] == "cancel"
        assert result["pending_draft_critique"] is None


class TestADeletionThePersonAskedToChange:
    """Unchanged by the extraction: a change asked of a deletion makes it an update."""

    _EVENT = {
        "event_id": "e1",
        "calendar_id": "primary",
        "summary": "Point hebdo",
        "start_datetime": "2026-12-11T10:00:00+01:00",
    }

    async def test_a_changed_deletion_comes_back_as_an_update_built_by_its_own_tool(self) -> None:
        modifier = _Modifier({"start_datetime": "2026-12-11T15:00:00+01:00"})

        _graph_, _config, result = await _edit(
            modifier, _draft("event_delete", self._EVENT), "t-delete-to-update"
        )

        shown = _shown(result)
        assert shown["draft_type"] == "event_update"
        assert shown["draft_content"]["start_datetime"] == "2026-12-11T15:00:00+01:00"
        assert shown["tool_name"] == DRAFT_TYPE_TO_TOOL["event_update"]

    async def test_a_deletion_whose_identity_alone_moved_stays_a_deletion(self) -> None:
        """What names the record is no change the person asked for (``PRESERVED_FIELDS_FOR_DIFF``)."""
        modifier = _Modifier({"calendar_id": "another"})

        _graph_, _config, result = await _edit(
            modifier, _draft("event_delete", self._EVENT), "t-delete-identity"
        )

        assert _shown(result)["draft_type"] == "event_delete"

    async def test_a_deletion_nothing_was_changed_of_stays_a_deletion(self) -> None:
        _graph_, _config, result = await _edit(
            _Modifier({}), _draft("event_delete", self._EVENT), "t-delete-kept"
        )

        shown = _shown(result)
        assert shown["draft_type"] == "event_delete"
        assert shown["clarification_question"] == (
            HitlMessages.get_draft_edit_changed_nothing("event_delete", "fr")
        )


class TestTheContactsTheTurnFound:
    """An instruction may name « their work address »: the modifier is told the addresses."""

    @staticmethod
    def _contact(name: str | None, *addresses: str) -> dict[str, Any]:
        payload: dict[str, Any] = {
            PEOPLE_API_FIELD_EMAIL_ADDRESSES: [{PEOPLE_API_FIELD_VALUE: a} for a in addresses]
        }
        if name is not None:
            payload[PEOPLE_API_FIELD_NAMES] = [{PEOPLE_API_FIELD_DISPLAY_NAME: name}]
        return {"type": REGISTRY_TYPE_CONTACT.upper(), "payload": payload}

    async def _asked_with(self, registry: dict[str, Any]) -> Any:
        """The contact context the modifier was handed for an edit, given the turn's registry."""
        handed: list[Any] = []

        class _Recording:
            async def modify(self, original_draft: dict[str, Any], **asked: Any) -> dict[str, Any]:
                handed.append(asked["contact_context"])
                return {**original_draft, "body": "changed"}

        with patch(_SERVICE, return_value=_Recording()):
            await edited(
                {"registry": registry},  # type: ignore[arg-type]
                _draft("email", {"to": "a@example.com", "body": "b"}),
                "utilise son adresse pro",
                user_language="fr",
                config={},
                iteration=1,
            )
        return handed[0]

    async def test_every_contact_with_an_address_is_offered_by_name(self) -> None:
        registry = {
            "c1": self._contact("Alice Martin", "alice@example.com", "alice@work.example"),
            "c2": self._contact(None, "someone@example.com"),
            "c3": self._contact("No Address"),
            "e1": {"type": "EVENT", "payload": {"summary": "Point"}},
            "gone": None,
        }

        assert await self._asked_with(registry) == [
            {"name": "Alice Martin", "emails": ["alice@example.com", "alice@work.example"]},
            {"name": DEFAULT_CONTACT_NAME, "emails": ["someone@example.com"]},
        ]

    async def test_a_registry_item_held_as_an_object_is_read_like_one_held_as_a_dict(self) -> None:
        """A checkpoint hands dicts, a live turn may hand the items themselves."""
        held = SimpleNamespace(
            type=SimpleNamespace(value=REGISTRY_TYPE_CONTACT.upper()),
            payload=self._contact("Bob Durand", "bob@example.com")["payload"],
        )

        assert await self._asked_with({"c1": held}) == [
            {"name": "Bob Durand", "emails": ["bob@example.com"]}
        ]

    @pytest.mark.parametrize("registry", [{}, {"e1": {"type": "EVENT", "payload": {}}}])
    async def test_a_turn_that_found_no_contact_offers_none(self, registry: dict[str, Any]) -> None:
        assert await self._asked_with(registry) is None


class TestAnEditOfACardThatShowsNothingEditable:
    async def test_a_responder_being_turned_off_is_answered_without_a_model(self) -> None:
        """Its type is editable, this card is not: one sentence, « it will be turned off »."""
        turned_off = {"enable": False, "subject": "", "body": "", "user_language": "fr"}
        modifier = _Modifier({"body": "never asked"})

        _graph_, _config, result = await _edit(
            modifier, _draft("vacation_responder", turned_off), "t-turned-off"
        )

        shown = _shown(result)
        assert shown["draft_content"] == turned_off
        assert shown["clarification_question"] == HitlMessages.get_draft_not_editable("fr")
        assert modifier.calls == 0, "no model is asked for a change nothing can make"


class TestWhatIsSaid:
    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    @pytest.mark.parametrize("refusal", list(EditRefusal))
    def test_every_refusal_is_said_in_the_person_s_language(
        self, refusal: EditRefusal, language: str
    ) -> None:
        said = HitlMessages.get_draft_edit_refused(refusal, language, limit=160)

        assert said.strip() and "{" not in said
        assert ("160" in said) is (
            refusal is EditRefusal.TOO_LONG
        ), "the bound, where one was crossed"
        if language != "en":
            assert said != HitlMessages.get_draft_edit_refused(refusal, "en", limit=160)

    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    @pytest.mark.parametrize("draft_type", sorted(EDIT_CONTRACTS))
    def test_every_held_card_names_what_it_lets_change(
        self, draft_type: str, language: str
    ) -> None:
        said = HitlMessages.get_draft_edit_changed_nothing(draft_type, language)
        general = HitlMessages.get_draft_edit_changed_nothing("event", language)

        assert said.strip() and "{" not in said
        assert said != general, "its own list, not the general sentence"
        if language != "en":
            assert said != HitlMessages.get_draft_edit_changed_nothing(draft_type, "en")

    def test_an_sms_card_says_only_its_words_change(self) -> None:
        assert "le message" in HitlMessages.get_draft_edit_changed_nothing("sms", "fr")
