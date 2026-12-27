"""A built-in lane of the workboard, from the chat (ADR-276, 2026-12-24).

« Idées » and « Bugs » are two lanes every board carries; a ticket filed there
is held by the administration and read by every administrator. From the chat
that is four seams between words and the service, each held here:

- **one word, `lane`, with a closed list** — on the two tools that file a
  ticket and on the one that lists them; published by the manifests with the
  values the schema refuses anything else for (ADR-184);
- **the card says what filing there means** — its lane, « held by the
  administration », and that administrators will read it; an ordinary ticket's
  card says none of it;
- **the ticket remembers the turn that created it** — the tool reads the run
  of its own turn, the confirmation carries it out of sight, the row stores it;
- **the application's own read narrows the same way** — its board section
  takes the lanes' closed list beside the categories.

What a READING tool says of a lane is held beside the tools
(``tools/test_workboard_tools.py``). The rules themselves (who holds it, who may
leave it) are the service's, proven on PostgreSQL; the real chat path is
driven there too (``tests/integration/test_application_workboard_feedback_lane.py``).
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError as SchemaError

from src.core.i18n_application_cards import APPLICATION_CARD_WORDS
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.workboard_create_schemas import (
    WorkboardCreateInput,
    WorkboardCreatePatch,
    WorkboardCreateSelection,
)
from src.domains.agents.application.workboard_create_spec import WORKBOARD_CREATE_OPERATION
from src.domains.agents.application.workboard_read_schemas import WorkboardUIQuery
from src.domains.agents.application.workboard_update_schemas import WorkboardUpdateInput
from src.domains.agents.tools import workboard_tools
from src.domains.agents.tools.workboard_creation_tool import _turn_reference
from src.domains.agents.tools.workboard_legacy_input import normalize_workboard_legacy
from src.domains.agents.workboard.catalogue_manifests import (
    create_ticket_catalogue_manifest,
    list_tickets_catalogue_manifest,
    update_ticket_catalogue_manifest,
)
from src.domains.users.models import User
from src.domains.workboard.constants import RUN_ID_MAX_CHARS, FeedbackLane

pytestmark = pytest.mark.unit

LANES = [lane.value for lane in FeedbackLane]
LANGUAGES = ["fr", "en", "de", "es", "it", "zh-CN"]
USER = uuid.uuid4()
CREATION = "src.domains.agents.tools.workboard_creation_tool"


def _selection(request: WorkboardCreateInput, **fields: Any) -> WorkboardCreateSelection:
    values: dict[str, Any] = {
        "request": request,
        "assignee_kind": "admin" if request.feedback_lane else "human",
        "holder_id": None,
        "holder_name": None,
        "parent_title": None,
        "owned_count": 0,
        "max_tickets": 5,
        "state_digest": "e" * 64,
    }
    return WorkboardCreateSelection(**{**values, **fields})


def _card(selection: WorkboardCreateSelection, language: str) -> str:
    draft = build_action_content(
        uuid.uuid4(),
        WORKBOARD_CREATE_OPERATION,
        WorkboardCreatePatch(workboard_create=selection),
        {"workboard_create": selection.public_scope()},
        {"workboard_create": selection.public_scope(after=True)},
    )
    lines = render_application_preview(
        draft.model_dump(mode="json"), get_draft_preview_labels(language), lambda value: value or ""
    )
    return str(lines)


def _parameter(manifest: Any, name: str) -> Any:
    return next(parameter for parameter in manifest.parameters if parameter.name == name)


class TestTheWordALaneIsSaidWith:
    @pytest.mark.parametrize(
        "tool",
        [
            workboard_tools.create_ticket_tool,
            workboard_tools.update_ticket_tool,
            workboard_tools.list_tickets_tool,
        ],
        ids=lambda tool: tool.name,
    )
    def test_the_tool_takes_it_with_the_boards_own_values(self, tool: Any) -> None:
        """The loop binds the SCHEMA: the closed list is read there, never in a description."""
        lane = tool.tool_call_schema.model_json_schema()["properties"]["lane"]
        offered = [option for option in lane.get("anyOf", [lane]) if "enum" in option]
        assert [option["enum"] for option in offered] == [LANES]

    @pytest.mark.parametrize(
        "manifest",
        [
            create_ticket_catalogue_manifest,
            update_ticket_catalogue_manifest,
            list_tickets_catalogue_manifest,
        ],
        ids=lambda manifest: manifest.name,
    )
    def test_the_manifest_publishes_the_same_closed_list(self, manifest: Any) -> None:
        """A bound the planner cannot read is a trap, not a contract (ADR-184)."""
        parameter = _parameter(manifest, "lane")
        assert not parameter.required
        assert [c.value for c in parameter.constraints if c.kind == "enum"] == [LANES]

    @pytest.mark.parametrize("lane", LANES)
    async def test_the_word_becomes_the_requests_field(self, lane: str) -> None:
        values = await normalize_workboard_legacy(MagicMock(), USER, "UTC", {"lane": lane})
        assert values == {"feedback_lane": lane}

    async def test_a_lane_nobody_mentioned_adds_nothing(self) -> None:
        assert await normalize_workboard_legacy(MagicMock(), USER, "UTC", {"title": "x"}) == {
            "title": "x"
        }

    @pytest.mark.parametrize(
        ("schema", "payload"),
        [
            (WorkboardCreateInput, {"title": "x"}),
            (WorkboardUpdateInput, {"ticket_id": str(uuid.uuid4())}),
        ],
        ids=["create", "update"],
    )
    def test_a_word_off_the_list_is_refused_by_the_request(
        self, schema: Any, payload: dict[str, Any]
    ) -> None:
        """The legacy word lands in a field the request refuses anything else for."""
        with pytest.raises(SchemaError):
            schema.model_validate({**payload, "feedback_lane": "praise"})


class TestTheCard:
    @pytest.mark.parametrize("language", LANGUAGES)
    @pytest.mark.parametrize("lane", LANES)
    def test_it_says_the_lane_the_holder_and_who_will_read_it(
        self, lane: str, language: str
    ) -> None:
        words = APPLICATION_CARD_WORDS[language]
        card = _card(
            _selection(WorkboardCreateInput(title="The reminder never rang", feedback_lane=lane)),
            language,
        )
        assert words["card.label.feedback_lane"] in card
        assert words["card.note.administrators_read_ticket"] in card

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_an_ordinary_tickets_card_says_none_of_it(self, language: str) -> None:
        words = APPLICATION_CARD_WORDS[language]
        card = _card(_selection(WorkboardCreateInput(title="Buy bread")), language)
        assert words["card.label.feedback_lane"] not in card
        assert words["card.note.administrators_read_ticket"] not in card


class TestTheTurnThatCreatedIt:
    def test_the_confirmation_carries_it_and_never_shows_it(self) -> None:
        """A register key is no fact of the ticket: it travels with the intent, out
        of the card's sight, and is not what the person is asked to approve."""
        selection = _selection(
            WorkboardCreateInput(title="x", feedback_lane="bugs"), created_run_id="run-42"
        )
        assert "created_run_id" not in selection.public_scope()
        assert "created_run_id" not in selection.public_scope(after=True)
        assert "run-42" not in _card(selection, "en")
        patch_ = WorkboardCreatePatch(workboard_create=selection)
        assert patch_.model_dump()["workboard_create"]["created_run_id"] == "run-42"

    def test_a_ticket_made_outside_a_turn_names_none(self) -> None:
        assert _selection(WorkboardCreateInput(title="x")).created_run_id is None

    async def test_the_tool_hands_over_the_run_of_its_own_turn(self) -> None:
        """Read from the turn's config by its ONE reader, never from the thread id."""
        seen: dict[str, Any] = {}

        async def prepare(db: Any, owner: uuid.UUID, request: Any, **kwargs: Any) -> Any:
            seen.update(kwargs)
            selection = _selection(request, created_run_id=kwargs.get("run_id"))
            return build_action_content(
                owner,
                WORKBOARD_CREATE_OPERATION,
                WorkboardCreatePatch(workboard_create=selection),
                {"workboard_create": selection.public_scope()},
                {"workboard_create": selection.public_scope(after=True)},
            )

        @asynccontextmanager
        async def session() -> Any:
            yield AsyncMock()

        runtime = SimpleNamespace(
            context=SimpleNamespace(user_id=str(USER), user_timezone="UTC", language="fr"),
            config={"configurable": {"thread_id": "thread-7"}, "metadata": {"run_id": "run-42"}},
            store=MagicMock(),
        )
        with (
            patch(f"{CREATION}.get_db_context", session),
            patch(f"{CREATION}.WorkboardService", return_value=MagicMock()),
            patch(f"{CREATION}.creation_access", AsyncMock(return_value=User(id=USER))),
            patch(f"{CREATION}.prepare_workboard_creation", prepare),
            patch(f"{CREATION}.save_command", AsyncMock()),
            patch(f"{CREATION}.get_user_preferences", AsyncMock(return_value=("UTC", "fr", "fr"))),
            patch(
                f"{CREATION}.validate_runtime_config",
                return_value=SimpleNamespace(user_id=str(USER)),
            ),
        ):
            result = await workboard_tools.create_ticket_tool.coroutine(
                title="The reminder never rang", lane="bugs", runtime=runtime
            )
        assert result.success is True
        assert seen == {"run_id": "run-42"}

    @pytest.mark.parametrize(
        ("config", "kept"),
        [
            ({"metadata": {"run_id": "r" * RUN_ID_MAX_CHARS}}, "r" * RUN_ID_MAX_CHARS),
            # Longer than the registers' own key: nothing could join it.
            ({"metadata": {"run_id": "r" * (RUN_ID_MAX_CHARS + 1)}}, None),
            # The thread is not the run: a turn that names none names none.
            ({"configurable": {"thread_id": "thread-7"}}, None),
            ({"metadata": {"run_id": ""}}, None),
        ],
        ids=["fits", "too-long", "thread-only", "empty"],
    )
    def test_only_a_reference_the_registers_can_hold_is_kept(
        self, config: dict[str, Any], kept: str | None
    ) -> None:
        assert _turn_reference(SimpleNamespace(config=config)) == kept


class TestTheApplicationsOwnRead:
    def test_its_board_section_takes_the_lanes_closed_list(self) -> None:
        query = WorkboardUIQuery(section="board", feedback_lanes=("bugs", "ideas"))
        assert query.feedback_lanes == ("bugs", "ideas")

    @pytest.mark.parametrize(
        "query",
        [
            {"section": "board", "feedback_lanes": ("praise",)},
            {"section": "board", "feedback_lanes": ()},
            # A filter of the board says nothing of another section.
            {"section": "summary", "feedback_lanes": ("bugs",)},
        ],
        ids=["off-the-list", "empty", "another-section"],
    )
    def test_anything_else_is_refused(self, query: dict[str, Any]) -> None:
        with pytest.raises(SchemaError):
            WorkboardUIQuery(**query)
