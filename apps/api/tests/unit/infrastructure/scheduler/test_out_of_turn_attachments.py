"""Files through the out-of-turn engine, both ways (LIA's own mailbox, spec 2026-12-23 §6).

A message the person sent with files hands them to its turn as the chat does an upload;
the files a turn MADE (the cards of its answer) come back with its result, so the surface
that answers can carry them. A routine, a ticket and a device message are unchanged: they
carry none and read none.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from src.core.conversation_execution import RunAdmission
from src.domains.attachments.urls import ATTACHMENT_PATH_PREFIX
from src.domains.document_generation.document_store import GENERATED_DOCUMENTS_METADATA_KEY
from src.domains.image_generation.image_store import GENERATED_IMAGES_METADATA_KEY
from src.infrastructure.scheduler.out_of_turn_run import (
    RunOutcome,
    StreamRequest,
    stream_instruction,
)
from tests.fixtures.instruction_runtime import instruction_runtime

pytestmark = pytest.mark.unit

USER = uuid.uuid4()
_AGENTS = "src.domains.agents.api.service.AgentService"


@pytest.fixture(autouse=True)
def runtime() -> Iterator[RunAdmission]:
    with instruction_runtime(USER) as admission:
        yield admission


def _request(**overrides: Any) -> StreamRequest:
    base: dict[str, Any] = {
        "user_id": USER,
        "prompt": "Résume ce document.",
        "session_id": "lia_mailbox_1",
        "language": "fr",
        "timezone": "Europe/Paris",
        "display_name": "Alice",
        "display_mode": "markdown",
        "timeout_seconds": 30,
        "max_attempts": 1,
        "retry_delay_seconds": 0,
    }
    base.update(overrides)
    return StreamRequest(**base)


class _Service:
    """An agent service whose turn answers at once, its last chunk as scripted."""

    def __init__(self, done: dict[str, Any] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.done = done

    def stream_chat_response(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)

        async def generator() -> Any:
            yield SimpleNamespace(type="token", content="Voici.", metadata=None)
            yield SimpleNamespace(type="done", content="", metadata=self.done)

        return generator()


def _card(attachment_id: uuid.UUID) -> dict[str, str]:
    return {"url": f"{ATTACHMENT_PATH_PREFIX}{attachment_id}", "filename": "file"}


async def test_the_files_a_message_carries_reach_its_turn_in_their_order() -> None:
    service = _Service()
    first, second = uuid.uuid4(), uuid.uuid4()

    with patch(_AGENTS, return_value=service):
        result = await stream_instruction(_request(attachment_ids=(first, second)))

    assert result.outcome is RunOutcome.SUCCESS
    assert service.calls[0]["attachment_ids"] == [first, second]


async def test_a_run_that_carries_no_file_hands_none() -> None:
    service = _Service()

    with patch(_AGENTS, return_value=service):
        await stream_instruction(_request())

    # None, as the chat sends a message with no upload — never an empty list.
    assert service.calls[0]["attachment_ids"] is None


async def test_the_files_a_turn_made_come_back_in_the_order_the_chat_draws_them() -> None:
    image, document = uuid.uuid4(), uuid.uuid4()
    service = _Service(
        {
            GENERATED_DOCUMENTS_METADATA_KEY: [_card(document)],
            GENERATED_IMAGES_METADATA_KEY: [_card(image)],
        }
    )

    with patch(_AGENTS, return_value=service):
        result = await stream_instruction(_request())

    assert result.made_files == (image, document)


async def test_a_card_that_names_no_stored_file_is_no_file_made() -> None:
    stored = uuid.uuid4()
    service = _Service(
        {
            GENERATED_IMAGES_METADATA_KEY: [
                {"url": "https://example.com/elsewhere.png"},
                _card(stored),
                _card(stored),
                "not a card",
            ]
        }
    )

    with patch(_AGENTS, return_value=service):
        result = await stream_instruction(_request())

    # A provider's picture is no file of LIA's, and a file shown twice is sent once.
    assert result.made_files == (stored,)


@pytest.mark.parametrize("done", [None, {}, {GENERATED_IMAGES_METADATA_KEY: None}])
async def test_a_turn_that_made_nothing_returns_no_file(done: dict[str, Any] | None) -> None:
    service = _Service(done)

    with patch(_AGENTS, return_value=service):
        result = await stream_instruction(_request())

    assert result.made_files == ()
