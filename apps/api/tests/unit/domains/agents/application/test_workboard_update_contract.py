"""Source-field growth, strict controls, private edit input and literal previews stay explicit."""

import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.i18n_application_cards import APPLICATION_CARD_WORDS
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.prompts import build_application_edit_prompt
from src.domains.agents.application.workboard_update_schemas import (
    WorkboardUpdateInput,
    WorkboardUpdatePatch,
    WorkboardUpdateSelection,
)
from src.domains.agents.application.workboard_update_spec import WORKBOARD_UPDATE_OPERATION
from src.domains.agents.drafts.card_html import to_html_card
from src.domains.agents.drafts.card_spec import CardSpec
from src.domains.agents.tools.workboard_tools import update_ticket_tool
from src.domains.agents.workboard.catalogue_manifests import update_ticket_catalogue_manifest
from src.domains.workboard.schemas import TicketUpdate

pytestmark = pytest.mark.unit


def test_full_source_update_schema_is_reviewed_and_bound_to_both_modes():
    assert set(TicketUpdate.model_fields) == {
        "title",
        "description",
        "priority",
        "status",
        "start_at",
        "due_at",
        "clear_start_at",
        "clear_due_at",
        "assignee",
        "assignee_user_id",
        "execution_mode",
        "follow",
        # Reviewed 2026-11-11: the ticket's lane. The service lets the OWNER
        # alone refile, and only under one of their own categories.
        "category_id",
        "clear_category",
        # Reviewed 2026-11-25 (lot 29b): the contract and the owner's choice
        # for a kept one — the owner's alone, a holder refused or ignored; a
        # rewritten contract drops the verdict that judged the old words.
        "done_when",
        "close_when_met",
        # Reviewed 2026-11-25 (lot 29c): the WHOLE list of tickets it comes
        # after — the owner's alone, a holder refused; an empty list clears it.
        # The card names the order before and after by TITLE (`comes_after`),
        # the named tickets are part of the proposal's state, and the links
        # are verified once written.
        "after",
        # Reviewed 2026-12-24: a built-in lane (ideas | bugs) — the owner's
        # alone, a holder refused like for a category. Entering it hands the
        # ticket to the administration, drops a pending draft and revokes a
        # run of LIA: the preview predicts all of it, so the card shows the
        # lane, the holder old → new and the note that administrators will read
        # it, and the persisted row is held to the predicted one.
        "feedback_lane",
    }
    assert set(WorkboardUpdateInput.model_fields) == set(TicketUpdate.model_fields) | {
        "ticket_id",
        "move",
        "run_now",
    }
    assert update_ticket_catalogue_manifest.mutation_policy == "draft"
    assert not update_ticket_catalogue_manifest.permissions.hitl_required
    request_schema = next(
        param.schema
        for param in update_ticket_catalogue_manifest.parameters
        if param.name == "request"
    )
    assert request_schema == WorkboardUpdateInput.model_json_schema()
    assert "request" in update_ticket_tool.tool_call_schema.model_json_schema()["properties"]
    assert not next(
        param.required
        for param in update_ticket_catalogue_manifest.parameters
        if param.name == "ticket"
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"run_now": "false"},
        {"follow": 1},
        {"clear_due_at": "true"},
        {"start_at": "2026-10-09T10:00:00"},
        {"move": {"status": "done", "position": True}},
        {"move": {"status": "done", "position": 0}, "status": "todo"},
        {"run_now": True, "status": "done"},
        {"due_at": "2026-10-09T10:00:00Z", "clear_due_at": True},
        {"clear_category": "true"},
        {"category_id": str(uuid4()), "clear_category": True},
        {"move": {"status": "done", "position": 0, "clear_category": "true"}},
        {"move": {"status": "done", "position": 0, "category_id": "not-a-uuid"}},
    ],
)
def test_malformed_or_contradictory_native_control_is_refused(changes):
    with pytest.raises(ValidationError):
        WorkboardUpdateInput.model_validate({"ticket_id": str(uuid4()), **changes})


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_update_preview_and_edit_prompt_boundaries(language):
    request_data = WorkboardUpdateInput(
        ticket_id=uuid4(), title="<script>New literal title</script>"
    )
    scope = WorkboardUpdateSelection(
        request=request_data,
        before={"title": "Old title"},
        after={"title": request_data.title},
        pending_preview=["<script>Pending source content</script>"],
        answer_note=None,
        answer=None,
        pending_before=True,
        pending_after=True,
        pending_approved=False,
        holder_name=None,
        owner_id=uuid4(),
        requires_peers=False,
        statuses=("todo",),
        events_before=1,
        expected_events=[],
        state_digest="e" * 64,
        result_digest="f" * 64,
    )
    draft = build_action_content(
        scope.owner_id,
        WORKBOARD_UPDATE_OPERATION,
        WorkboardUpdatePatch(workboard_update=scope),
        {"workboard_update": scope.public_scope()},
        {"workboard_update": scope.public_scope(after=True)},
    )
    labels = get_draft_preview_labels(language)
    lines = render_application_preview(
        draft.model_dump(mode="json"), labels, lambda value: value or ""
    )
    html = to_html_card(CardSpec(emoji="", title="", separator=": ", lines=tuple(lines)))
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert APPLICATION_CARD_WORDS[language]["card.label.title"] in str(lines)
    assert "state_digest" not in str(lines) and "result_digest" not in str(lines)
    prompt = build_application_edit_prompt(draft.model_dump(mode="json"), "Change the title")
    assert json.loads(prompt[1]["content"])["intent"] == request_data.model_dump(
        mode="json", exclude_none=True
    )
    assert (
        "state_digest" not in str(prompt)
        and "pending_preview" not in str(prompt)
        and "expected_events" not in str(prompt)
    )


def _selection(request: WorkboardUpdateInput, **order: object) -> WorkboardUpdateSelection:
    return WorkboardUpdateSelection(
        request=request,
        before={"title": "Send the report"},
        after={"title": "Send the report"},
        pending_preview=[],
        answer_note=None,
        answer=None,
        pending_before=False,
        pending_after=False,
        pending_approved=False,
        holder_name=None,
        owner_id=uuid4(),
        requires_peers=False,
        statuses=("todo",),
        events_before=1,
        expected_events=[],
        state_digest="e" * 64,
        result_digest="f" * 64,
        **order,
    )


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_the_update_confirmation_names_the_order_before_and_after(language):
    """A ticket row holds no order: the card says, by TITLE, what the ticket
    came after and what it will come after — somebody's own text, escaped."""
    selected = _selection(
        WorkboardUpdateInput(ticket_id=uuid4(), after=[uuid4()]),
        order_before=["<i>Write</i> the report"],
        order_after=["Review the report"],
    )
    assert selected.public_scope()["comes_after"] == ["<i>Write</i> the report"]
    assert selected.public_scope(after=True)["comes_after"] == ["Review the report"]
    draft = build_action_content(
        selected.owner_id,
        WORKBOARD_UPDATE_OPERATION,
        WorkboardUpdatePatch(workboard_update=selected),
        {"workboard_update": selected.public_scope()},
        {"workboard_update": selected.public_scope(after=True)},
    )
    lines = render_application_preview(
        draft.model_dump(mode="json"), get_draft_preview_labels(language), lambda value: value or ""
    )
    html = to_html_card(CardSpec(emoji="", title="", separator=": ", lines=tuple(lines)))
    assert "&lt;i&gt;Write&lt;/i&gt; the report" in html and "<i>Write</i>" not in html
    assert "Review the report" in html


def test_an_update_that_leaves_the_order_alone_names_none():
    selected = _selection(WorkboardUpdateInput(ticket_id=uuid4(), priority="high"))
    assert selected.public_scope()["comes_after"] is None
    assert selected.public_scope(after=True)["comes_after"] is None


def test_the_update_confirmation_names_the_category_it_files_under():
    """Before and after carry the ticket row; the NAME of the lane it lands in
    is said beside them, because a row only holds an id."""
    from src.domains.agents.application.workboard_update_schemas import WorkboardUpdateSelection

    assert "category_name" in WorkboardUpdateSelection.model_fields
    selected = WorkboardUpdateSelection.model_construct(
        request=WorkboardUpdateInput(ticket_id=uuid4(), category_id=uuid4()),
        before={},
        after={},
        pending_preview=[],
        answer_note=None,
        answer=None,
        pending_before=False,
        pending_after=False,
        pending_approved=False,
        holder_name=None,
        category_name="Home",
    )
    assert selected.public_scope()["category_name"] == "Home"
    assert selected.public_scope(after=True)["category_name"] == "Home"
