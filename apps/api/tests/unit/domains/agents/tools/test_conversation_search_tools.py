"""The conversation search tool — what was SAID, word for word, in any discussion.

Long-term memory holds what LIA distilled; this lookup returns the real messages,
cut around the words, through the door the history search field asks too
(``conversations.discussion_search``, proven on PostgreSQL). Here: what the tool
hands the model — who said it and when, on the person's clock —, the run's own
question left out, the period and the author it narrows to, the next page, what
was said around a passage, the bounds the manifest publishes, and a refusal that
never reads as « never said ».
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TypedDict, Unpack
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_SEARCH_AROUND_CHARS,
    CONVERSATION_SEARCH_AROUND_SPAN,
    CONVERSATION_SEARCH_EXCERPT_CHARS,
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
)
from src.core.conversation_target import ConversationKind
from src.core.field_names import FIELD_RUN_ID
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.display.passage import passage_excerpt
from src.domains.agents.memory.catalogue_manifests import (
    CONVERSATION_SPEAKERS,
    MEMORY_AGENT_MANIFEST,
    search_conversations_catalogue_manifest,
)
from src.domains.agents.tools import conversation_search_tools
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.conversations.discussion_search import (
    DiscussionHit,
    DiscussionSearchPage,
    DiscussionSurroundings,
)
from src.domains.conversations.exchange_history_models import ExchangeAuthor
from src.infrastructure.database.keyset import Keyset

pytestmark = pytest.mark.unit

_RUN = "run-asking"
_SAID_AT = datetime(2026, 10, 3, 12, 15, tzinfo=UTC)


class _HitOver(TypedDict, total=False):
    """What a test changes of a message the door found."""

    message_id: UUID
    role: str
    created_at: datetime
    conversation_id: UUID
    conversation_kind: ConversationKind | None
    conversation_title: str | None
    conversation_revision: int | None
    in_discussion: bool
    automated: bool


def _hit(content: str, **over: Unpack[_HitOver]) -> DiscussionHit:
    return replace(
        DiscussionHit(
            message_id=uuid4(),
            role="user",
            content=content,
            created_at=_SAID_AT,
            conversation_id=uuid4(),
            conversation_kind=ConversationKind.MAIN,
            conversation_title=None,
            conversation_revision=0,
        ),
        **over,
    )


def _page(*hits: DiscussionHit, more: bool = False) -> DiscussionSearchPage:
    return DiscussionSearchPage(hits=list(hits), has_more=more)


def _runtime(zone: str = "Europe/Paris") -> SimpleNamespace:
    context = LiaRuntimeContext(user_id=uuid4(), thread_id="t", conversation_id="t", timezone=zone)
    return SimpleNamespace(context=context, config={"metadata": {FIELD_RUN_ID: _RUN}})


class _NoSession:
    async def __aenter__(self) -> object:
        return object()

    async def __aexit__(self, *_exc: object) -> None:
        return None


def _no_session() -> _NoSession:
    return _NoSession()


class _Doors:
    """The three reads of the door and the account's switch, as the tool is handed them."""

    def __init__(
        self,
        page: DiscussionSearchPage | None = None,
        *,
        around: DiscussionSurroundings | None = None,
        position: Keyset | None = None,
        history_on: bool = True,
        never_said: tuple[str, ...] = (),
    ) -> None:
        self.search = AsyncMock(return_value=page or _page())
        self.around = AsyncMock(return_value=around)
        self.position = AsyncMock(return_value=position)
        self.history_on = AsyncMock(return_value=history_on)
        self.never_said = AsyncMock(return_value=never_said)

    @property
    def asked(self) -> dict[str, object]:
        """What the one search the tool made asked: its words, then its named filters."""
        assert self.search.await_args is not None
        _db, _owner, words = self.search.await_args.args
        return {"search": words, **self.search.await_args.kwargs}


async def _call(
    doors: _Doors, zone: str = "Europe/Paris", **arguments: object
) -> UnifiedToolOutput:
    config = SimpleNamespace(user_id=str(uuid4()))
    with (
        patch.object(conversation_search_tools, "validate_runtime_config", return_value=config),
        patch.object(conversation_search_tools, "search_discussions", doors.search),
        patch.object(conversation_search_tools, "read_around", doors.around),
        patch.object(conversation_search_tools, "position_of", doors.position),
        patch.object(conversation_search_tools, "words_never_said", doors.never_said),
        patch.object(conversation_search_tools, "exchange_history_enabled", doors.history_on),
        patch.object(conversation_search_tools, "get_db_context", _no_session),
    ):
        output = await conversation_search_tools.search_conversations_tool.coroutine(
            runtime=_runtime(zone), **arguments
        )
    # The tool's own contract: every path answers the one output type.
    assert isinstance(output, UnifiedToolOutput)
    return output


class TestPassages:
    async def test_the_real_messages_reach_the_model_with_who_said_them_and_when(
        self,
    ) -> None:
        annex = _hit(
            "Le devis de la toiture est arrivé",
            role="assistant",
            conversation_kind=ConversationKind.SECONDARY,
            conversation_title="Travaux",
        )
        mine = _hit("Mon devis")
        doors = _Doors(_page(annex, mine))

        output = await _call(doors, query="devis")

        assert output.success is True
        assert output.structured_data["count"] == 2
        assert output.structured_data["more"] is False
        first, second = output.structured_data["passages"]
        assert first == {
            "ref": str(annex.message_id),
            "discussion": "Travaux",
            "said_by": "assistant",
            # The person's clock: 12:15 UTC is 14:15 in Paris in October.
            "said_at": "2026-10-03T14:15+02:00",
            "excerpt": "Le devis de la toiture est arrivé",
        }
        assert (second["ref"], second["discussion"], second["said_by"]) == (
            str(mine.message_id),
            "main",
            "person",
        )
        assert doors.asked["search"] == "devis"

    async def test_a_passage_of_a_discussion_deleted_since_says_so(self) -> None:
        gone = _hit(
            "Un devis d'avant",
            conversation_kind=None,
            conversation_title=None,
            conversation_revision=None,
            in_discussion=False,
        )

        output = await _call(_Doors(_page(gone)), query="devis")

        assert output.structured_data["passages"][0]["discussion"] == "deleted discussion"

    async def test_a_routine_s_replayed_instruction_is_marked_and_nothing_else_is(
        self,
    ) -> None:
        replayed = _hit("Devis du matin", automated=True)
        typed = _hit("Devis tapé")

        output = await _call(_Doors(_page(replayed, typed)), query="devis")

        first, second = output.structured_data["passages"]
        assert first["routine_instruction"] is True
        assert "routine_instruction" not in second

    async def test_the_question_of_this_run_is_never_its_own_answer(self) -> None:
        doors = _Doors()

        await _call(doors, query="devis")

        assert doors.asked["excluding_run"] == _RUN

    async def test_an_empty_result_is_a_success_that_says_nothing_was_said(
        self,
    ) -> None:
        output = await _call(_Doors(), query="devis")

        assert output.success is True
        assert output.structured_data == {"passages": [], "count": 0, "more": False}
        assert "no" in output.message.lower()

    async def test_an_empty_search_of_several_words_names_the_words_no_message_holds(
        self,
    ) -> None:
        """Every word must be there: an empty result says which one stood in the way."""
        doors = _Doors(never_said=("piscine",))

        output = await _call(doors, query="devis  piscine", said_by="person")

        assert output.success is True
        assert output.structured_data == {
            "passages": [],
            "count": 0,
            "more": False,
            "words_not_found": ["piscine"],
        }
        assert "piscine" in output.message
        # Asked as the search was: its words, its narrowing, and this run left out.
        assert doors.never_said.await_args is not None
        _db, _owner, words = doors.never_said.await_args.args
        assert words == "devis  piscine"
        assert doors.never_said.await_args.kwargs == {
            "excluding_run": _RUN,
            "said_by": ExchangeAuthor.PERSON,
            "since": None,
            "until": None,
        }

    async def test_an_empty_search_whose_words_are_each_said_says_they_never_meet(
        self,
    ) -> None:
        output = await _call(_Doors(), query="devis toiture")

        assert output.structured_data["words_not_found"] == []
        assert "together" in output.message

    async def test_an_empty_search_none_of_whose_words_was_said_is_not_told_to_drop_them(
        self,
    ) -> None:
        """« Search again without them » would leave no word at all."""
        output = await _call(_Doors(never_said=("devis", "toiture")), query="devis - toiture")

        assert output.structured_data["words_not_found"] == ["devis", "toiture"]
        assert "without them" not in output.message
        assert "more likely written" in output.message

    async def test_an_empty_search_of_one_word_asks_nothing_more(self) -> None:
        doors = _Doors()

        await _call(doors, query="devis")

        doors.never_said.assert_not_awaited()

    async def test_a_search_that_found_asks_nothing_more(self) -> None:
        doors = _Doors(_page(_hit("Le devis de la toiture")))

        output = await _call(doors, query="devis toiture")

        doors.never_said.assert_not_awaited()
        assert "words_not_found" not in output.structured_data

    async def test_an_empty_next_page_asks_nothing_more(self) -> None:
        """Nothing older: an earlier page already found the words together."""
        doors = _Doors(position=Keyset(at=_SAID_AT, id=uuid4()))

        output = await _call(doors, query="devis toiture", older_than=str(uuid4()))

        doors.never_said.assert_not_awaited()
        assert "words_not_found" not in output.structured_data

    async def test_more_matches_than_returned_are_said_with_the_way_to_read_them(
        self,
    ) -> None:
        output = await _call(_Doors(_page(_hit("devis"), more=True)), query="devis")

        assert output.structured_data["more"] is True
        assert "more" in output.message.lower() and "older_than" in output.message

    async def test_a_history_switched_off_is_said_never_read_as_nothing_said(
        self,
    ) -> None:
        output = await _call(_Doors(history_on=False), query="devis")

        assert output.success is True
        assert "switched off" in output.message

    async def test_a_history_that_is_on_adds_no_word(self) -> None:
        output = await _call(_Doors(), query="devis")

        assert "switched off" not in output.message


class TestWhatIsAsked:
    @pytest.mark.parametrize(
        "query",
        [
            "d" * (CONVERSATION_SEARCH_MIN_LENGTH - 1),
            "d" * (CONVERSATION_SEARCH_MAX_LENGTH + 1),
        ],
    )
    async def test_words_out_of_the_published_bounds_are_refused(self, query: str) -> None:
        doors = _Doors()

        output = await _call(doors, query=query)

        assert output.success is False
        assert output.error_code == "INVALID_INPUT"
        doors.search.assert_not_awaited()

    @pytest.mark.parametrize("query", [None, "", "   "])
    async def test_no_word_reads_the_newest_messages(self, query: str | None) -> None:
        doors = _Doors(_page(_hit("Bonjour")))

        output = await _call(doors, query=query)

        assert output.success is True
        assert doors.asked["search"] is None

    @pytest.mark.parametrize(
        ("said_by", "author"),
        [
            ("person", ExchangeAuthor.PERSON),
            ("assistant", ExchangeAuthor.LIA),
            (None, None),
        ],
    )
    async def test_the_author_asked_for_reaches_the_door(
        self, said_by: str | None, author: ExchangeAuthor | None
    ) -> None:
        doors = _Doors()

        await _call(doors, said_by=said_by)

        assert doors.asked["said_by"] is author

    async def test_an_unknown_author_is_refused_with_the_vocabulary(self) -> None:
        doors = _Doors()

        output = await _call(doors, said_by="someone")

        assert output.success is False
        assert output.error_code == "INVALID_PARAM_VALUE"
        assert all(speaker in output.message for speaker in CONVERSATION_SPEAKERS)
        doors.search.assert_not_awaited()

    async def test_a_period_is_whole_days_on_the_person_s_clock(self) -> None:
        """A day is the person's day: in New York, 3 November starts at 05:00 UTC."""
        doors = _Doors()

        await _call(
            doors,
            zone="America/New_York",
            start_date="2026-11-03",
            end_date="2026-11-04",
        )

        assert doors.asked["since"] == datetime(2026, 11, 3, 5, 0, tzinfo=UTC)
        assert doors.asked["until"] == datetime(2026, 11, 5, 5, 0, tzinfo=UTC)

    async def test_no_period_leaves_both_bounds_open(self) -> None:
        doors = _Doors()

        await _call(doors, query="devis")

        assert (doors.asked["since"], doors.asked["until"]) == (None, None)

    async def test_a_date_that_cannot_be_read_is_refused_never_replaced(self) -> None:
        doors = _Doors()

        output = await _call(doors, query="devis", start_date="yesterday")

        assert output.success is False
        assert output.error_code == "INVALID_INPUT"
        assert "yesterday" in output.message
        doors.search.assert_not_awaited()

    async def test_a_period_that_ends_before_it_starts_is_refused(self) -> None:
        doors = _Doors()

        output = await _call(doors, start_date="2026-11-04", end_date="2026-11-03")

        assert output.success is False
        assert output.error_code == "INVALID_PARAM_VALUE"
        doors.search.assert_not_awaited()


class TestTheNextPage:
    async def test_the_last_passage_s_ref_resumes_the_search_after_it(self) -> None:
        last = uuid4()
        position = Keyset(at=_SAID_AT, id=last)
        doors = _Doors(_page(_hit("Devis plus ancien")), position=position)

        output = await _call(doors, query="devis", older_than=str(last))

        assert output.success is True
        doors.position.assert_awaited_once()
        assert doors.position.await_args.args[2] == last
        assert doors.asked["before"] == position

    async def test_no_ref_starts_from_the_newest(self) -> None:
        doors = _Doors()

        await _call(doors, query="devis")

        assert doors.asked["before"] is None
        doors.position.assert_not_awaited()

    async def test_a_ref_the_account_does_not_hold_is_refused(self) -> None:
        doors = _Doors(position=None)

        output = await _call(doors, query="devis", older_than=str(uuid4()))

        assert output.success is False
        assert output.error_code == "NOT_FOUND"
        doors.search.assert_not_awaited()

    async def test_a_ref_that_is_no_ref_is_refused_before_any_read(self) -> None:
        doors = _Doors()

        output = await _call(doors, query="devis", older_than="the last one")

        assert output.success is False
        assert output.error_code == "INVALID_INPUT"
        doors.position.assert_not_awaited()
        doors.search.assert_not_awaited()


class TestReadingAround:
    async def test_what_was_said_around_a_passage_is_read_oldest_first(self) -> None:
        before = _hit("Tu as le devis ?", created_at=datetime(2026, 10, 3, 12, 10, tzinfo=UTC))
        asked = _hit("Le voici, signé.", role="assistant")
        after = _hit("Merci", created_at=datetime(2026, 10, 3, 12, 20, tzinfo=UTC))
        around = DiscussionSurroundings(
            hits=[before, asked, after],
            anchor=asked.message_id,
            earlier=True,
            later=False,
        )
        doors = _Doors(around=around)

        output = await _call(doors, around=str(asked.message_id))

        assert output.success is True
        assert doors.around.await_args.args[2] == asked.message_id
        assert doors.around.await_args.kwargs == {"span": CONVERSATION_SEARCH_AROUND_SPAN}
        passages = output.structured_data["passages"]
        assert [passage["excerpt"] for passage in passages] == [
            "Tu as le devis ?",
            "Le voici, signé.",
            "Merci",
        ]
        assert [passage.get("asked", False) for passage in passages] == [
            False,
            True,
            False,
        ]
        assert [passage["said_by"] for passage in passages] == [
            "person",
            "assistant",
            "person",
        ]
        assert output.structured_data["count"] == 3
        assert (output.structured_data["earlier"], output.structured_data["later"]) == (
            True,
            False,
        )
        assert "more" not in output.structured_data
        doors.search.assert_not_awaited()

    async def test_a_message_read_around_keeps_more_than_an_excerpt_and_says_its_cut(
        self,
    ) -> None:
        long = "mot " * 1000
        asked = _hit(long)
        around = DiscussionSurroundings(
            hits=[asked], anchor=asked.message_id, earlier=False, later=False
        )

        output = await _call(_Doors(around=around), around=str(asked.message_id))

        excerpt = output.structured_data["passages"][0]["excerpt"]
        assert CONVERSATION_SEARCH_EXCERPT_CHARS < len(excerpt) <= CONVERSATION_SEARCH_AROUND_CHARS
        assert excerpt.endswith("…")

    async def test_a_passage_the_account_does_not_hold_is_refused(self) -> None:
        output = await _call(_Doors(around=None), around=str(uuid4()))

        assert output.success is False
        assert output.error_code == "NOT_FOUND"

    @pytest.mark.parametrize(
        "other",
        [
            {"query": "devis"},
            {"said_by": "person"},
            {"start_date": "2026-11-03"},
            {"end_date": "2026-11-03"},
            {"older_than": str(UUID(int=1))},
        ],
    )
    async def test_reading_around_is_asked_alone(self, other: dict[str, str]) -> None:
        doors = _Doors()

        output = await _call(doors, around=str(uuid4()), **other)

        assert output.success is False
        assert output.error_code == "INVALID_INPUT"
        doors.around.assert_not_awaited()
        doors.search.assert_not_awaited()

    async def test_a_ref_that_is_no_ref_is_refused_before_any_read(self) -> None:
        doors = _Doors()

        output = await _call(doors, around="that message")

        assert output.success is False
        assert output.error_code == "INVALID_INPUT"
        doors.around.assert_not_awaited()

    @pytest.mark.parametrize("blank", ["", "   "])
    async def test_a_blank_value_is_a_parameter_left_out(self, blank: str) -> None:
        """A model writes « "" » for what it leaves out: a blank is no value, here as in a date."""
        doors = _Doors(_page(_hit("Le devis est arrivé")))

        output = await _call(
            doors,
            query="devis",
            around=blank,
            older_than=blank,
            said_by=blank,
            start_date=blank,
            end_date=blank,
        )

        assert output.success is True
        doors.around.assert_not_awaited()
        doors.position.assert_not_awaited()
        assert doors.asked == {
            "search": "devis",
            "limit": settings.conversation_search_tool_max_results,
            "before": None,
            "excluding_run": _RUN,
            "said_by": None,
            "since": None,
            "until": None,
        }

    async def test_blank_filters_do_not_stand_in_the_way_of_reading_around(
        self,
    ) -> None:
        asked = uuid4()
        doors = _Doors(
            around=DiscussionSurroundings(
                hits=[_hit("Le devis est arrivé", message_id=asked)],
                anchor=asked,
                earlier=False,
                later=False,
            )
        )

        output = await _call(doors, around=str(asked), query=" ", said_by="", older_than="")

        assert output.success is True
        doors.around.assert_awaited_once()
        doors.search.assert_not_awaited()


class TestBounds:
    async def test_max_results_is_clamped_to_the_published_ceiling(self) -> None:
        ceiling = settings.conversation_search_tool_max_results
        doors = _Doors()

        await _call(doors, query="devis", max_results=ceiling + 50)

        assert doors.asked["limit"] == ceiling

    def test_the_manifest_publishes_what_the_tool_enforces(self) -> None:
        params = {p.name: p for p in search_conversations_catalogue_manifest.parameters}
        query = {c.kind: c.value for c in params["query"].constraints}
        ceiling = {c.kind: c.value for c in params["max_results"].constraints}
        speakers = {c.kind: c.value for c in params["said_by"].constraints}

        assert query == {
            "min_length": CONVERSATION_SEARCH_MIN_LENGTH,
            "max_length": CONVERSATION_SEARCH_MAX_LENGTH,
        }
        assert ceiling == {
            "minimum": 1,
            "maximum": settings.conversation_search_tool_max_results,
        }
        assert speakers == {"enum": list(CONVERSATION_SPEAKERS)}
        assert not any(parameter.required for parameter in params.values())

    def test_the_manifest_and_the_schema_name_the_same_parameters_in_the_same_words(
        self,
    ) -> None:
        """The loop binds the schema, the planner reads the manifest: one wording for both."""
        fields = conversation_search_tools.search_conversations_tool.args_schema.model_fields
        described = {name: field.description for name, field in fields.items()}
        published = {
            parameter.name: parameter.description
            for parameter in search_conversations_catalogue_manifest.parameters
        }

        assert published == {name: described[name] for name in published}
        assert set(described) - set(published) <= {"runtime"}

    def test_the_query_s_wording_says_how_its_words_are_read(self) -> None:
        """A wording states what the code enforces (ADR-284): every word, in any order."""
        params = {p.name: p for p in search_conversations_catalogue_manifest.parameters}
        wording = params["query"].description.lower()

        assert "every word" in wording and "any order" in wording

    def test_the_span_read_around_a_passage_is_published(self) -> None:
        params = {p.name: p for p in search_conversations_catalogue_manifest.parameters}

        assert str(CONVERSATION_SEARCH_AROUND_SPAN) in params["around"].description

    def test_the_memory_agent_offers_it(self) -> None:
        assert "search_conversations_tool" in MEMORY_AGENT_MANIFEST.tools


class TestExcerpt:
    def test_a_short_message_is_whole(self) -> None:
        assert passage_excerpt("Le devis est arrivé.", "devis", 280) == "Le devis est arrivé."

    def test_a_long_message_is_cut_around_the_words_found_without_accents(self) -> None:
        text = "début " * 80 + "la RÉUNION de lundi" + " fin" * 80

        excerpt = passage_excerpt(text, "reunion", width=60)

        assert "RÉUNION" in excerpt
        assert excerpt.startswith("…") and excerpt.endswith("…")
        assert len(excerpt) <= 62

    @pytest.mark.parametrize("needle", ["Réunion", "RÉUNION", "l’équipe réunion"])
    def test_the_words_searched_are_read_without_their_case_and_accents_too(
        self, needle: str
    ) -> None:
        """The fold runs on BOTH sides: what was typed with an accent finds what was not."""
        text = "début " * 80 + "la reunion de l'equipe" + " fin" * 80

        excerpt = passage_excerpt(text, needle, width=60)

        assert "reunion" in excerpt
        assert excerpt.startswith("…") and excerpt.endswith("…")

    def test_a_long_message_is_cut_around_the_first_word_found_whichever_it_is(
        self,
    ) -> None:
        """The words searched stand far apart: the excerpt shows the first the message holds."""
        text = (
            "début " * 80 + "le DEVIS signé" + " milieu" * 80 + " la toiture refaite" + " fin" * 80
        )

        excerpt = passage_excerpt(text, "toiture, devis", width=60)

        assert "DEVIS" in excerpt and "toiture" not in excerpt
        assert excerpt.startswith("…") and excerpt.endswith("…")
        assert len(excerpt) <= 62

    def test_markup_never_reaches_the_model(self) -> None:
        excerpt = passage_excerpt(
            '<div class="lia-card"><p>Le <b>devis</b> signé</p></div>', "devis", 280
        )

        assert "<" not in excerpt and "devis" in excerpt

    def test_words_that_cannot_be_located_give_the_beginning(self) -> None:
        excerpt = passage_excerpt("x" * 500, "devis", width=40)

        assert excerpt == "x" * 39 + "…"

    def test_no_word_gives_the_beginning(self) -> None:
        excerpt = passage_excerpt("y" * 500, "", width=40)

        assert excerpt == "y" * 39 + "…"
