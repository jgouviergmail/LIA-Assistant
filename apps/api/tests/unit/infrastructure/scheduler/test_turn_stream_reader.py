"""What one generation said, read chunk by chunk: the ONE reader of a turn's stream.

The out-of-turn engine and the resident's door read the same chunks through it: the
answer (the post-processed one when the stream sent it), the question the turn stopped
on with the id a decision must name, the failure the stream announced, and what the
``done`` chunk declares.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from src.core.constants import (
    INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE,
    USAGE_LIMIT_EXCEEDED_ERROR_CODE,
)
from src.domains.agents.services.nothing_new import DONE_KEY as NOTHING_NEW_DONE_KEY
from src.domains.agents.services.unanswered import DONE_KEY as UNANSWERED_DONE_KEY
from src.domains.agents.services.unanswered import FAILURE_CODE as UNANSWERED_FAILURE_CODE
from src.domains.attachments.urls import attachment_url
from src.domains.document_generation.document_store import GENERATED_DOCUMENTS_METADATA_KEY
from src.domains.image_generation.image_store import GENERATED_IMAGES_METADATA_KEY
from src.infrastructure.scheduler.turn_stream_reader import (
    StreamFailure,
    TurnInterrupt,
    TurnStreamReader,
)

pytestmark = pytest.mark.unit


def chunk(kind: str, content: Any = "", metadata: dict[str, Any] | None = None) -> SimpleNamespace:
    return SimpleNamespace(type=kind, content=content, metadata=metadata)


def _read(*chunks: SimpleNamespace) -> TurnStreamReader:
    reader = TurnStreamReader()
    for one in chunks:
        reader.feed(one)
    return reader


class TestTheAnswer:
    def test_the_replacement_is_the_answer_not_the_deltas(self) -> None:
        reader = _read(chunk("token", "brouillon"), chunk("content_replacement", "réponse finale"))
        assert reader.answer == "réponse finale"

    def test_with_no_replacement_the_deltas_are_the_answer_in_order(self) -> None:
        reader = _read(chunk("token", "Bon"), chunk("token", "jour"))
        assert reader.answer == "Bonjour"

    def test_a_stream_that_said_nothing_has_an_empty_answer_and_no_question(self) -> None:
        reader = _read(chunk("done", metadata={}))
        assert (reader.answer, reader.interrupt, reader.failure) == ("", None, None)

    def test_a_chunk_whose_content_is_not_text_adds_nothing(self) -> None:
        reader = _read(chunk("token", {"not": "text"}), chunk("token", "ok"))
        assert reader.answer == "ok"


class TestTheQuestion:
    def test_a_question_carries_its_id_and_its_drafts(self) -> None:
        reader = _read(
            chunk(
                "hitl_interrupt_metadata",
                metadata={
                    "message_id": "q-1",
                    "action_requests": [
                        {
                            "type": "draft_critique",
                            "draft_id": "d-1",
                            "draft_type": "reminder_delete",
                            "draft_content": {"id": "r1"},
                            "tool_name": "delete_reminder_tool",
                        }
                    ],
                },
            ),
            chunk("hitl_interrupt_complete", metadata={"generated_question": " Supprimer ? "}),
        )

        interrupt = reader.interrupt

        assert interrupt is not None
        assert (interrupt.question_id, interrupt.kind, interrupt.question) == (
            "q-1",
            "draft_critique",
            "Supprimer ?",
        )
        assert interrupt.drafts[0].draft_type == "reminder_delete"
        assert interrupt.draft == {
            "draft_id": "d-1",
            "draft_type": "reminder_delete",
            "draft_content": {"id": "r1"},
            "tool_name": "delete_reminder_tool",
        }

    def test_with_no_settled_question_its_own_tokens_are_the_question(self) -> None:
        reader = _read(
            chunk(
                "hitl_interrupt_metadata",
                metadata={"message_id": "q-2", "action_requests": [{"type": "clarification"}]},
            ),
            chunk("hitl_question_token", "Quelle "),
            chunk("hitl_question_token", "date ?"),
        )

        interrupt = reader.interrupt

        assert interrupt is not None
        assert (interrupt.kind, interrupt.question, interrupt.draft) == (
            "clarification",
            "Quelle date ?",
            None,
        )

    def test_a_question_that_names_no_action_still_stops_the_turn(self) -> None:
        reader = _read(chunk("hitl_interrupt_metadata", metadata={}))

        interrupt = reader.interrupt

        assert interrupt is not None
        assert (interrupt.kind, interrupt.question_id) == ("unknown", "")

    def test_a_batch_lists_every_draft_it_confirms(self) -> None:
        batch = [
            {"draft_id": "d-1", "draft_type": "email", "draft_content": {"to": "a"}},
            {"draft_id": "d-2", "draft_type": "email", "draft_content": {"to": "b"}},
        ]
        reader = _read(
            chunk(
                "hitl_interrupt_metadata",
                metadata={
                    "message_id": "q-3",
                    "action_requests": [
                        {"type": "draft_critique", **batch[0], "batch_drafts": batch}
                    ],
                },
            )
        )

        interrupt = reader.interrupt

        assert interrupt is not None and interrupt.draft is not None
        assert interrupt.draft["batch"] == batch

    def test_a_question_built_by_hand_needs_no_id(self) -> None:
        # The callers that carry a question on (a ticket, a device) build one without it.
        assert TurnInterrupt(kind="clarification", question="?").question_id == ""


class TestTheFailure:
    def test_the_streams_own_verdict_is_kept_with_its_code(self) -> None:
        reader = _read(
            chunk("token", "début"),
            chunk("error", "the provider failed", metadata={"error_code": "llm_error"}),
        )
        assert reader.failure == StreamFailure(code="llm_error", message="the provider failed")
        assert reader.failure.is_quota is False

    @pytest.mark.parametrize(
        "code", [USAGE_LIMIT_EXCEEDED_ERROR_CODE, INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE]
    )
    def test_a_ceilings_refusal_is_read_from_its_code_never_from_its_words(self, code: str) -> None:
        reader = _read(chunk("error", "", metadata={"error_code": code}))
        assert reader.failure is not None and reader.failure.is_quota is True

    def test_an_error_with_no_code_is_still_a_failure(self) -> None:
        reader = _read(chunk("error", "boom"))
        assert reader.failure == StreamFailure(code=None, message="boom")

    def test_an_answer_the_model_did_not_write_is_a_failure(self) -> None:
        reader = _read(
            chunk("token", "désolé"), chunk("done", metadata={UNANSWERED_DONE_KEY: "refused"})
        )
        assert reader.failure is not None
        assert reader.failure.code == UNANSWERED_FAILURE_CODE
        assert "refused" in reader.failure.message

    def test_the_streams_verdict_comes_before_the_unwritten_answer(self) -> None:
        reader = _read(
            chunk("error", "x", metadata={"error_code": "llm_error"}),
            chunk("done", metadata={UNANSWERED_DONE_KEY: "empty"}),
        )
        assert reader.failure is not None and reader.failure.code == "llm_error"


class TestWhatTheEndDeclares:
    def test_the_register_the_answer_was_said_in(self) -> None:
        reader = _read(chunk("done", metadata={"expressivity": {"register": "warm"}}))
        assert reader.register == "warm"

    def test_nothing_new_only_on_an_explicit_declaration(self) -> None:
        assert _read(chunk("done", metadata={NOTHING_NEW_DONE_KEY: True})).nothing_new is True
        assert _read(chunk("done", metadata={NOTHING_NEW_DONE_KEY: "true"})).nothing_new is False
        assert _read(chunk("done", metadata={})).nothing_new is False

    def test_the_files_the_answers_cards_show_in_the_chats_order(self) -> None:
        image, document = uuid4(), uuid4()
        reader = _read(
            chunk(
                "done",
                metadata={
                    GENERATED_DOCUMENTS_METADATA_KEY: [{"url": attachment_url(document)}],
                    GENERATED_IMAGES_METADATA_KEY: [
                        {"url": attachment_url(image)},
                        {"url": "https://elsewhere.example/picture.png"},
                    ],
                },
            )
        )
        assert reader.made_files == (image, document)

    def test_an_end_that_declares_nothing_reads_nothing(self) -> None:
        reader = _read(chunk("done"))
        assert (reader.register, reader.nothing_new, reader.made_files) == (None, False, ())
