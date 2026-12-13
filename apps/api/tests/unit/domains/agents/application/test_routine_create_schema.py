"""Studio creation is strict, including nested conditions and approval intent."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.prompts import build_application_edit_prompt
from src.domains.agents.application.routine_create_schemas import (
    RoutineCreatePatch,
    RoutineCreateRequest,
    RoutineCreationValues,
)
from src.domains.agents.application.routine_spec import ROUTINE_CREATE_OPERATION

pytestmark = pytest.mark.unit


def test_native_condition_creation_carries_every_studio_setting() -> None:
    request = RoutineCreateRequest.model_validate(
        {
            "title": "Inbox",
            "action_prompt": "Summarize receipts",
            "trigger_kind": "condition",
            "condition_config": {"type": "mail_match", "query": "receipt"},
            "requires_approval": True,
            "execution_mode": "pipeline",
        }
    )
    assert request.requires_approval is True and request.execution_mode == "pipeline"
    assert request.recurrence is None


@pytest.mark.parametrize(
    "extra",
    [
        {"owner_id": "foreign"},
        {"requires_approval": "false"},
        {"condition_config": {"type": "mail_match", "query": "receipt", "secret": "injected"}},
        {"recurrence": {}},
    ],
)
def test_native_creation_refuses_implicit_approval_and_unknown_fields(
    extra: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        RoutineCreateRequest.model_validate(
            {
                "title": "Inbox",
                "action_prompt": "Summarize receipts",
                "trigger_kind": "condition",
                "condition_config": {"type": "mail_match", "query": "receipt"},
                **extra,
            }
        )


@pytest.mark.parametrize("language", ["fr", "en", "es", "de", "it", "zh-CN"])
def test_creation_preview_keeps_all_configuration_and_editor_cannot_choose_identity(
    language: str,
) -> None:
    identity = uuid4()
    request = RoutineCreateRequest.model_validate(
        {
            "title": "Inbox",
            "action_prompt": "Summarize receipts",
            "trigger_kind": "condition",
            "condition_config": {"type": "mail_match", "query": "receipt"},
            "requires_approval": True,
            "execution_mode": "pipeline",
        }
    )
    patch = RoutineCreatePatch(
        routine_to_create=RoutineCreationValues(
            id=identity, user_timezone="Europe/Paris", configuration=request
        )
    )
    content = build_action_content(
        uuid4(),
        ROUTINE_CREATE_OPERATION,
        patch,
        {"routine_to_create": None},
        patch.model_dump(mode="json", exclude_unset=True),
        command_id=identity,
    ).model_dump(mode="json")
    lines = render_application_preview(
        content, DRAFT_PREVIEW_LABELS[language], lambda value: value or ""
    )
    # Every setting in words: the instruction, what is watched, the option set on — and
    # never the minted identity. A condition is no wall time: no zone to name.
    labels = DRAFT_PREVIEW_LABELS[language]
    card = str(lines)
    assert "Summarize receipts" in card and "receipt" in card
    assert labels["card.label.asks_first"] in card and "requires_approval" not in card
    assert str(identity) not in card
    prompt = build_application_edit_prompt(content, "Change title")
    assert str(identity) not in str(prompt)
    assert "user_timezone" not in str(prompt)


def _creation_lines(language: str, configuration: dict[str, object]) -> str:
    identity = uuid4()
    patch = RoutineCreatePatch(
        routine_to_create=RoutineCreationValues(
            id=identity,
            user_timezone="Europe/Paris",
            configuration=RoutineCreateRequest.model_validate(configuration),
        )
    )
    content = build_action_content(
        uuid4(),
        ROUTINE_CREATE_OPERATION,
        patch,
        {"routine_to_create": None},
        patch.model_dump(mode="json", exclude_unset=True),
        command_id=identity,
    ).model_dump(mode="json")
    return str(
        render_application_preview(content, DRAFT_PREVIEW_LABELS[language], lambda v: v or "")
    )


@pytest.mark.parametrize("language", ["fr", "en", "es", "de", "it", "zh-CN"])
def test_a_routine_on_calls_says_where_its_secret_is_drawn(language: str) -> None:
    """ADR-386: the secret never reaches the chat, so the card says where to draw it."""
    note = DRAFT_PREVIEW_LABELS[language]["card.note.webhook_secret"]

    on_calls = _creation_lines(
        language, {"title": "Door", "action_prompt": "Who rang", "trigger_kind": "webhook"}
    )
    on_condition = _creation_lines(
        language,
        {
            "title": "Inbox",
            "action_prompt": "Summarize receipts",
            "trigger_kind": "condition",
            "condition_config": {"type": "mail_match", "query": "receipt"},
        },
    )

    assert note and note in on_calls
    assert note not in on_condition
