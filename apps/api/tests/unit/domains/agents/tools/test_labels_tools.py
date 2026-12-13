"""Unit tests for labels_tools disambiguation handling.

Regression coverage for the 2026-07 codebase audit (wave 1):
- The disambiguation dict returned by ``execute_api_call`` has no
  ``label_id`` key, but ``DeleteLabelDraftTool.format_registry_response``
  accessed ``result["label_id"]`` unconditionally -> KeyError -> the user got
  a generic INTERNAL_ERROR instead of the disambiguation question.
- ``ApplyLabelsTool``/``RemoveLabelsTool`` reported the disambiguation dict
  through ``action_success`` -> the LLM believed the action succeeded.
"""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.agents.tools.label_draft_execution import DeleteLabelDirectTool
from src.domains.agents.tools.labels_tools import (
    ApplyLabelsTool,
    CreateLabelTool,
    DeleteLabelDraftTool,
    RemoveLabelsTool,
    UpdateLabelTool,
)
from src.domains.connectors.models import ConnectorType
from src.domains.shared.inbox_moves import InboxMoves, install_inbox_listener

# ============================================================================
# FIXTURES
# ============================================================================

CANDIDATES = [
    {"id": "Label_1", "name": "Perso/Factures"},
    {"id": "Label_2", "name": "Travail/Factures"},
]


@pytest.fixture
def user_id():
    """Generate test user ID."""
    return uuid4()


@pytest.fixture
def ambiguous_client():
    """Gmail client mock whose label resolution is ambiguous."""
    client = AsyncMock()
    client.is_system_label = lambda name: False
    client.resolve_label_with_disambiguation = AsyncMock(
        return_value={"resolved": False, "candidates": CANDIDATES}
    )
    return client


# ============================================================================
# REGRESSION: delete of an ambiguous label must ask, not crash (audit item 7)
# ============================================================================


@pytest.mark.unit
async def test_delete_ambiguous_label_returns_disambiguation_not_error(ambiguous_client, user_id):
    """The disambiguation path must produce a non-success output with the question."""
    tool = DeleteLabelDraftTool()

    result = await tool.execute_api_call(
        ambiguous_client, user_id, label_name="Factures", language="fr"
    )
    output = tool.format_registry_response(result)  # KeyError before the fix

    assert output.success is False
    assert output.message == result["message"]
    assert output.metadata.get("requires_disambiguation") is True
    assert output.metadata.get("candidates") == CANDIDATES


@pytest.mark.unit
async def test_apply_ambiguous_label_is_not_reported_as_success(ambiguous_client, user_id):
    """Apply on an ambiguous label must not claim the labels were applied."""
    tool = ApplyLabelsTool()

    result = await tool.execute_api_call(
        ambiguous_client, user_id, message_ids=["m1"], label_names=["Factures"], language="fr"
    )
    output = tool.format_registry_response(result)

    assert output.success is False
    assert output.metadata.get("requires_disambiguation") is True


@pytest.mark.unit
async def test_remove_ambiguous_label_is_not_reported_as_success(ambiguous_client, user_id):
    """Remove on an ambiguous label must not claim the labels were removed."""
    tool = RemoveLabelsTool()

    result = await tool.execute_api_call(
        ambiguous_client, user_id, message_ids=["m1"], label_names=["Factures"], language="fr"
    )
    output = tool.format_registry_response(result)

    assert output.success is False
    assert output.metadata.get("requires_disambiguation") is True


# ============================================================================
# A label put by the assistant settles the inbox analysis' proposal (2026-12-12)
# ============================================================================


@pytest.mark.unit
async def test_a_label_the_assistant_puts_is_told_to_the_inbox_analysis(user_id, monkeypatch):
    """The analysis proposed a label for these mails: they are filed, its proposal settled."""
    from src.domains.agents.tools import labels_tools

    client = AsyncMock()
    client.is_system_label = lambda name: False
    client.resolve_label_with_disambiguation = AsyncMock(
        return_value={"resolved": True, "label": {"id": "Label_1", "name": "Factures"}}
    )
    noted = AsyncMock()
    monkeypatch.setattr(labels_tools, "note_inbox_moves", noted)

    result = await ApplyLabelsTool().execute_api_call(
        client, user_id, message_ids=["m1", "m2"], label_names=["Factures"], language="fr"
    )

    assert result["success"] is True
    [moves] = noted.await_args.args
    assert (moves.user_id, moves.labelled) == (user_id, ("m1", "m2"))


# ============================================================================
# A LABEL MADE, RENAMED OR DELETED REACHES THE INBOX ANALYSIS (2026-12-12)
# ============================================================================


@pytest.fixture
def heard() -> list[InboxMoves]:
    """What the inbox analysis hears: it forgets the listing of the labels it keeps."""
    heard: list[InboxMoves] = []

    async def listener(moves: InboxMoves) -> None:
        heard.append(moves)

    install_inbox_listener(listener)
    return heard


def _gmail() -> AsyncMock:
    client = AsyncMock()
    client.is_system_label = lambda name: False
    client.connector_type = ConnectorType.GOOGLE_GMAIL
    client.credentials = None
    client.resolve_label_with_disambiguation = AsyncMock(
        return_value={"resolved": False, "candidates": []}
    )
    client.create_label = AsyncMock(return_value={"id": "Label_9", "name": "Factures"})
    return client


@pytest.mark.unit
class TestTheLabelsChangedReachTheAnalysis:
    async def test_a_label_made(self, heard: list[InboxMoves], user_id) -> None:
        await CreateLabelTool().execute_api_call(_gmail(), user_id, name="Factures", language="fr")

        assert [moves.labels_changed for moves in heard] == [True]

    async def test_a_label_renamed(self, heard: list[InboxMoves], user_id) -> None:
        client = _gmail()
        client.resolve_label_with_disambiguation = AsyncMock(
            side_effect=[
                {"resolved": True, "label": {"id": "Label_1", "name": "Old"}},
                {"resolved": False, "candidates": []},
            ]
        )
        client.update_label = AsyncMock(return_value={"id": "Label_1", "name": "New"})

        await UpdateLabelTool().execute_api_call(
            client, user_id, label_name="Old", new_name="New", language="fr"
        )

        assert [moves.labels_changed for moves in heard] == [True]

    async def test_a_label_made_to_be_applied(self, heard: list[InboxMoves], user_id) -> None:
        client = _gmail()

        await ApplyLabelsTool().execute_api_call(
            client, user_id, message_ids=["m1"], label_names=["Factures"], language="fr"
        )

        assert [(moves.labels_changed, moves.labelled) for moves in heard] == [
            (True, ()),
            (False, ("m1",)),
        ]

    async def test_a_label_deleted_once_confirmed(self, heard: list[InboxMoves], user_id) -> None:
        await DeleteLabelDirectTool().execute_api_call(
            _gmail(), user_id, label_id="Label_1", label_name="Factures", language="fr"
        )

        assert [moves.labels_changed for moves in heard] == [True]

    async def test_a_label_that_could_not_be_made_tells_nothing(
        self, heard: list[InboxMoves], user_id
    ) -> None:
        client = _gmail()
        client.create_label = AsyncMock(side_effect=RuntimeError("gmail refused"))

        with pytest.raises(RuntimeError):
            await CreateLabelTool().execute_api_call(client, user_id, name="X", language="fr")

        assert heard == []
