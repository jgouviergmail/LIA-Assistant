"""Source growth is visible in schemas and demands a deliberate semantic review."""

import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.i18n_application_cards import APPLICATION_CARD_WORDS
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.prompts import build_application_edit_prompt
from src.domains.agents.application.workboard_create_schemas import (
    WorkboardCreateInput,
    WorkboardCreatePatch,
    WorkboardCreateSelection,
)
from src.domains.agents.application.workboard_create_spec import WORKBOARD_CREATE_OPERATION
from src.domains.agents.drafts.card_html import to_html_card
from src.domains.agents.drafts.card_spec import CardSpec
from src.domains.agents.workboard.catalogue_manifests import create_ticket_catalogue_manifest
from src.domains.workboard.schemas import TicketCreate

pytestmark = pytest.mark.unit


def test_source_fields_extend_request_but_require_semantic_review():
    fields = {
        "title",
        "description",
        "priority",
        "status",
        "start_at",
        "due_at",
        "assignee",
        "assignee_user_id",
        "parent_id",
        "execution_mode",
        "follow",
        # Reviewed 2026-11-11: the lane a ticket is born in — one of the
        # owner's own categories, or its parent's when it is a step.
        "category_id",
        # Reviewed 2026-11-25 (lot 29b): the contract « Terminé quand… », the
        # owner's words bounded by the service, and the owner's choice that a
        # kept one closes the ticket — strict, so no string is coerced into it.
        "done_when",
        "close_when_met",
        # Reviewed 2026-11-25 (lot 29c): the tickets it comes after — the
        # owner's own, bounded by the service and refused before anything is
        # written. The card names them by TITLE (`comes_after`), read again at
        # execution, and the links are verified once the ticket is created.
        "after",
        # Reviewed 2026-12-24: a built-in lane of the board (ideas | bugs), a
        # closed list the schema refuses anything else for. The service then
        # decides the holder (the administration, LIA or a peer refused), files
        # it under no category and makes its author follow it — all normalised
        # BEFORE the card, which says the lane, « held by the administration »
        # and that administrators will read it; the stored row is verified
        # against that normalised request.
        "feedback_lane",
    }
    assert set(TicketCreate.model_fields) == fields == set(WorkboardCreateInput.model_fields)
    assert (
        next(p for p in create_ticket_catalogue_manifest.parameters if p.name == "request").schema
        == WorkboardCreateInput.model_json_schema()
    )
    assert create_ticket_catalogue_manifest.mutation_policy == "draft"
    for extra in (
        {"owner_user_id": str(uuid4())},
        {"follow": "true"},
        {"close_when_met": "true"},
        {"start_at": "2026-10-09T12:00:00"},
    ):
        with pytest.raises(ValidationError):
            WorkboardCreateInput(title="Ticket", **extra)


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_ticket_creation_escapes_brief_and_excludes_private_context(language):
    request = WorkboardCreateInput(
        title="<script>title</script>",
        description="<script>literal brief</script>",
        assignee="lia",
        execution_mode="pipeline",
    )
    selected = WorkboardCreateSelection(
        request=request,
        assignee_kind="lia",
        holder_id=None,
        holder_name=None,
        parent_title=None,
        owned_count=0,
        max_tickets=5,
        state_digest="e" * 64,
    )
    draft = build_action_content(
        uuid4(),
        WORKBOARD_CREATE_OPERATION,
        WorkboardCreatePatch(workboard_create=selected),
        {"workboard_create": selected.public_scope()},
        {"workboard_create": selected.public_scope(after=True)},
    )
    labels = get_draft_preview_labels(language)
    lines = render_application_preview(
        draft.model_dump(mode="json"), labels, lambda value: value or ""
    )
    html = to_html_card(CardSpec(emoji="", title="", separator=": ", lines=tuple(lines)))
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert APPLICATION_CARD_WORDS[language]["card.note.lia_may_run_ticket"] in str(lines)
    assert "state_digest" not in str(lines)
    editor = build_application_edit_prompt(draft.model_dump(mode="json"), "Make this my own task")
    assert json.loads(editor[1]["content"])["intent"] == request.model_dump(mode="json")
    assert "state_digest" not in str(editor) and "e" * 64 not in str(editor)


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_the_confirmation_names_the_category_the_ticket_is_filed_under(language):
    """The person confirms a NAME, never an id — and the name is their own
    text, escaped like the title beside it."""
    category = uuid4()
    selected = WorkboardCreateSelection(
        request=WorkboardCreateInput(title="Paint the hall", category_id=category),
        assignee_kind="human",
        holder_id=None,
        holder_name=None,
        parent_title=None,
        category_name="<b>Home</b>",
        owned_count=0,
        max_tickets=5,
        state_digest="e" * 64,
    )
    scope = selected.public_scope()
    assert scope["category_name"] == "<b>Home</b>"
    assert scope["configuration"]["category_id"] == str(category)
    draft = build_action_content(
        uuid4(),
        WORKBOARD_CREATE_OPERATION,
        WorkboardCreatePatch(workboard_create=selected),
        {"workboard_create": scope},
        {"workboard_create": selected.public_scope(after=True)},
    )
    lines = render_application_preview(
        draft.model_dump(mode="json"), get_draft_preview_labels(language), lambda value: value or ""
    )
    html = to_html_card(CardSpec(emoji="", title="", separator=": ", lines=tuple(lines)))
    assert "&lt;b&gt;Home&lt;/b&gt;" in html and "<b>Home</b>" not in html


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_the_confirmation_names_the_tickets_it_comes_after(language):
    """The person confirms TITLES, in the order asked — the request holds ids —
    and a title is somebody's own text, escaped like the one beside it."""
    first, second = uuid4(), uuid4()
    selected = WorkboardCreateSelection(
        request=WorkboardCreateInput(title="Send the report", after=[first, second]),
        assignee_kind="lia",
        holder_id=None,
        holder_name=None,
        parent_title=None,
        comes_after=["<b>Write</b> the report", "Review the report"],
        owned_count=2,
        max_tickets=5,
        state_digest="e" * 64,
    )
    scope = selected.public_scope()
    assert scope["comes_after"] == ["<b>Write</b> the report", "Review the report"]
    assert scope["configuration"]["after"] == [str(first), str(second)]
    assert selected.public_scope(after=True)["comes_after"] == scope["comes_after"]
    draft = build_action_content(
        uuid4(),
        WORKBOARD_CREATE_OPERATION,
        WorkboardCreatePatch(workboard_create=selected),
        {"workboard_create": scope},
        {"workboard_create": selected.public_scope(after=True)},
    )
    lines = render_application_preview(
        draft.model_dump(mode="json"), get_draft_preview_labels(language), lambda value: value or ""
    )
    html = to_html_card(CardSpec(emoji="", title="", separator=": ", lines=tuple(lines)))
    assert "&lt;b&gt;Write&lt;/b&gt; the report" in html and "<b>Write</b>" not in html
    assert "Review the report" in html


def test_a_ticket_that_comes_after_nothing_says_an_empty_order():
    selected = WorkboardCreateSelection(
        request=WorkboardCreateInput(title="Sort the mail"),
        assignee_kind="human",
        holder_id=None,
        holder_name=None,
        parent_title=None,
        owned_count=0,
        max_tickets=5,
        state_digest="e" * 64,
    )
    assert selected.public_scope()["comes_after"] == []


def test_a_ticket_filed_under_nothing_says_so_explicitly():
    selected = WorkboardCreateSelection(
        request=WorkboardCreateInput(title="Sort the mail"),
        assignee_kind="human",
        holder_id=None,
        holder_name=None,
        parent_title=None,
        owned_count=0,
        max_tickets=5,
        state_digest="e" * 64,
    )
    assert selected.public_scope()["category_name"] is None
