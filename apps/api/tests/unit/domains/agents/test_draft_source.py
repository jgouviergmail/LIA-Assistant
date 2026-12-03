"""A confirmation's provider binding survives serialization and cannot be edited into existence."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from src.domains.agents.draft_source import (
    SourceTarget,
    SourceTargetChangedError,
    capture_source_target,
    confirmed_source_target,
    preserve_source_target,
)
from src.domains.agents.drafts.models import (
    Draft,
    DraftType,
    EventDeleteDraftInput,
    FileDeleteDraftInput,
)
from src.domains.agents.drafts.preview_renderer import render_confirmation_card
from src.domains.agents.drafts.result_renderer import render_execution_result
from src.domains.agents.drafts.service import DraftService
from src.domains.agents.services.hitl.draft_modifier import DraftModificationService
from src.domains.agents.services.streaming.service import _serialize_registry_items
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit


def _client(binding: str | None = "synthetic") -> MagicMock:
    return MagicMock(
        credentials=ConnectorCredentials(access_token="unused", account_binding=binding)
    )


@pytest.mark.parametrize("container", [None, "calendar@example.org"])
def test_every_source_field_round_trips(container: str | None) -> None:
    client = _client()
    captured = capture_source_target(
        client, ConnectorType.GOOGLE_CALENDAR, item_id="record", container_id=container
    )
    restored = SourceTarget.model_validate_json(captured.model_dump_json())
    assert restored == captured
    assert (
        confirmed_source_target(
            {"source_target": restored.model_dump(mode="json")},
            client,
            ConnectorType.GOOGLE_CALENDAR,
            item_id="record",
            container_id=container,
        )
        == captured
    )


def test_unknown_legacy_credentials_cannot_mint_provenance() -> None:
    with pytest.raises(SourceTargetChangedError):
        capture_source_target(_client(None), ConnectorType.GOOGLE_DRIVE, item_id="record")


@pytest.mark.parametrize(
    "field,value",
    [("source_binding", ""), ("item_id", True), ("container_id", True), ("untrusted", "ignored")],
)
def test_malformed_or_unrecognized_source_fields_are_rejected(field: str, value: object) -> None:
    source = capture_source_target(_client(), ConnectorType.GOOGLE_CALENDAR, item_id="record")
    with pytest.raises(ValidationError):
        SourceTarget.model_validate({**source.model_dump(mode="json"), field: value})


@pytest.mark.parametrize(
    "kind", [DraftType.EVENT_DELETE, DraftType.EVENT_UPDATE, DraftType.FILE_DELETE]
)
def test_draft_edit_keeps_original_binding_and_owns_its_copy(kind: DraftType) -> None:
    source = capture_source_target(_client(), ConnectorType.GOOGLE_CALENDAR, item_id="record")
    original = Draft(type=kind, content={"source_target": source.model_dump(mode="json")})
    edited = original.mark_modified({"source_target": {"item_id": "forged"}, "summary": "Changed"})
    assert edited.content["source_target"] == original.content["source_target"]
    edited.content["source_target"]["item_id"] = "after-edit mutation"
    assert original.content["source_target"]["item_id"] == "record"


def test_legacy_draft_editor_cannot_invent_a_source() -> None:
    assert preserve_source_target(
        {}, {"source_target": {"item_id": "forged"}, "summary": "Changed"}
    ) == {"summary": "Changed"}


def test_event_and_file_input_models_preserve_the_same_contract() -> None:
    source = capture_source_target(_client(), ConnectorType.GOOGLE_DRIVE, item_id="record")
    event = EventDeleteDraftInput(event_id="record", source_target=source)
    file = FileDeleteDraftInput(file_id="record", source_target=source)
    for model in (event, file):
        assert model.model_dump(mode="json")["source_target"] == source.model_dump(mode="json")


@pytest.mark.parametrize("bound", [False, True])
async def test_actual_model_editor_cannot_read_replace_or_mint_source(bound: bool) -> None:
    source = capture_source_target(_client(), ConnectorType.GOOGLE_CALENDAR, item_id="record")
    original: dict[str, object] = {"event_id": "record", "summary": "Original"}
    if bound:
        original["source_target"] = source.model_dump(mode="json")
    model = MagicMock(
        ainvoke=AsyncMock(
            return_value=AIMessage(
                content=json.dumps(
                    {
                        "summary": "Changed",
                        "source_target": {"item_id": "forged"},
                        "event_id": "forged",
                    }
                )
            )
        )
    )
    with patch("src.domains.agents.services.hitl.draft_modifier.get_llm", return_value=model):
        edited = await DraftModificationService().modify(
            original, "Change the title", "event_update", "en", config={"metadata": {}}
        )
    assert edited["summary"] == "Changed"
    assert edited["event_id"] == "record"
    assert edited.get("source_target") == original.get("source_target")
    assert model.ainvoke.await_args is not None
    prompt = json.dumps(model.ainvoke.await_args.args[0])
    assert "source_target" not in prompt and source.source_binding not in prompt


@pytest.mark.parametrize(
    "kind", [DraftType.EVENT_UPDATE, DraftType.EVENT_DELETE, DraftType.FILE_DELETE]
)
def test_source_stays_internal_in_actual_tool_message_preview_and_result(kind: DraftType) -> None:
    source = capture_source_target(_client(), ConnectorType.GOOGLE_CALENDAR, item_id="record")
    content = {
        "event_id": "record",
        "file_id": "record",
        "summary": "Synthetic",
        "name": "Synthetic",
        "source_target": source.model_dump(mode="json"),
    }
    output = DraftService().create_draft(kind, content, user_language="en")
    assert next(iter(output.registry_updates.values())).payload["content"]["source_target"]
    preview = render_confirmation_card(Draft(type=kind, content=content), "en")
    result = render_execution_result(
        {
            "status": "success",
            "draft_type": kind.value,
            "message": "Completed",
            "data": {"_draft_content": content},
        }
    )
    for rendered in (compose_tool_message(output, tool_name="source-proof"), preview, result):
        assert rendered is not None
        assert "source_target" not in rendered and source.source_binding not in rendered
    # The browser receives the registry over SSE: the server keeps its source proof.
    streamed = json.dumps(_serialize_registry_items(output.registry_updates))
    assert "source_target" not in streamed and source.source_binding not in streamed
    assert "Synthetic" in streamed
