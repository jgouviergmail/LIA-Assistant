"""One reading of « the provider declined to answer » (ADR-303 amendment 2026-11-24).

Each fixture is the shape the installed adapter leaves on the message, read the
way ``test_output_truncation`` reads a budget stop.
"""

from __future__ import annotations

from typing import Any

import httpx
import openai
import pytest
from google.genai.types import BlockedReason
from langchain_core.exceptions import ModelRefusalError
from langchain_core.messages import AIMessage
from langchain_openai.chat_models.base import OpenAIRefusalError

from src.infrastructure.llm.output_refusal import (
    REFUSAL_REASONS,
    discarded_reason,
    failed_parse_refusal,
    provider_refusal,
)

pytestmark = pytest.mark.unit


def _message(metadata: dict[str, Any] | None = None, **extra: Any) -> AIMessage:
    return AIMessage(content="", response_metadata=metadata or {}, additional_kwargs=extra)


class TestTheProvidersOwnVerdict:
    def test_an_anthropic_refusal_names_its_category(self) -> None:
        """The category the stream hook carries over (``with_refusal_category``)."""
        message = _message(
            {
                "stop_reason": "refusal",
                "stop_details": {"type": "refusal", "category": "reasoning_extraction"},
            }
        )

        assert provider_refusal(message) == "reasoning_extraction"

    def test_the_cryptanalysis_category_is_named(self) -> None:
        """Opus 5.5 and the 5.6 pair refuse cryptography research under it (refusal
        categories page, 2026-12-21); the pinned SDK does not list it yet."""
        message = _message(
            {
                "stop_reason": "refusal",
                "stop_details": {"type": "refusal", "category": "cryptanalysis"},
            }
        )

        assert provider_refusal(message) == "cryptanalysis"

    def test_an_anthropic_refusal_without_its_category_is_a_bare_refusal(self) -> None:
        """What the client kept before the hook: ``stop_reason`` alone."""
        assert provider_refusal(_message({"stop_reason": "refusal"})) == "refusal"

    def test_a_category_nobody_declared_is_a_bare_refusal(self) -> None:
        """A label stays bounded whatever a vendor adds tomorrow."""
        message = _message(
            {"stop_reason": "refusal", "stop_details": {"category": "something_new"}}
        )

        assert provider_refusal(message) == "refusal"

    def test_an_openai_refusal_field(self) -> None:
        assert (
            provider_refusal(_message({"finish_reason": "stop"}, refusal="I can't help with that."))
            == "refusal"
        )

    def test_an_openai_content_filter(self) -> None:
        assert provider_refusal(_message({"finish_reason": "content_filter"})) == "content_filter"

    def test_a_refusal_the_responses_api_writes_in_the_content(self) -> None:
        """No ``refusal`` beside the content there, and the status says « completed »: the
        block is the only verdict (read in the installed adapter, 2026-12-22)."""
        message = AIMessage(
            content=[{"type": "refusal", "refusal": "I can't help with that.", "id": "msg_1"}],
            response_metadata={"status": "completed"},
        )

        assert provider_refusal(message) == "refusal"

    def test_the_responses_api_content_filter(self) -> None:
        """The words written before the filter read as a finished answer otherwise."""
        message = AIMessage(
            content=[{"type": "text", "text": "Half"}],
            response_metadata={
                "status": "incomplete",
                "incomplete_details": {"reason": "content_filter"},
            },
        )

        assert provider_refusal(message) == "content_filter"

    @pytest.mark.parametrize(
        "finish",
        [
            "SAFETY",
            "PROHIBITED_CONTENT",
            "BLOCKLIST",
            "SPII",
            "IMAGE_SAFETY",
            "IMAGE_PROHIBITED_CONTENT",
        ],
    )
    def test_a_gemini_safety_stop(self, finish: str) -> None:
        assert provider_refusal(_message({"finish_reason": finish})) == "safety"

    @pytest.mark.parametrize("finish", ["RECITATION", "LANGUAGE", "IMAGE_RECITATION"])
    def test_a_gemini_stop_on_what_was_being_written(self, finish: str) -> None:
        """« Token generation stopped because of potential recitation »: half a sentence."""
        message = AIMessage(content="Half", response_metadata={"finish_reason": finish})

        assert provider_refusal(message) == "content_filter"

    def test_a_question_gemini_blocked(self) -> None:
        """A blocked question has no candidate, so no ``finish_reason``: streamed, the
        adapter keeps the feedback on the prompt."""
        message = _message({"prompt_feedback": {"block_reason": BlockedReason.PROHIBITED_CONTENT}})

        assert provider_refusal(message) == "safety"

    def test_every_reason_is_declared(self) -> None:
        answered = {
            provider_refusal(_message({"stop_reason": "refusal"})),
            provider_refusal(_message({"finish_reason": "content_filter"})),
            provider_refusal(_message({"finish_reason": "SAFETY"})),
        }

        assert answered <= REFUSAL_REASONS


class TestWhatIsToBeDiscarded:
    """Two verdicts take back what was written, a complete call included; a cut does not."""

    @pytest.mark.parametrize(
        ("metadata", "reason"),
        [
            ({"stop_reason": "refusal", "stop_details": {"category": "cyber"}}, "cyber"),
            ({"finish_reason": "content_filter"}, "content_filter"),
            ({"stop_reason": "schema_enforcement_failed"}, "schema_unmatched"),
            ({"stop_reason": "max_tokens"}, None),
            ({"finish_reason": "length"}, None),
            ({"stop_reason": "end_turn"}, None),
            ({}, None),
        ],
    )
    def test_the_verdict_decides(self, metadata: dict[str, Any], reason: str | None) -> None:
        call = {"name": "t", "args": {"a": 1}, "id": "c1", "type": "tool_call"}
        message = AIMessage(content="", response_metadata=metadata, tool_calls=[call])

        assert discarded_reason(message) == reason

    def test_nothing_is_no_verdict(self) -> None:
        assert discarded_reason(None) is None


def _attached(body: object) -> Exception:
    """What langchain-openai does to the SDK's own failure: the response beside it."""
    error = ValueError("the JSON is cut")
    error.__dict__["response"] = httpx.Response(200, json=body)
    return error


class TestARefusalMetInsideTheCall:
    """The OpenAI SDK parses a strict answer itself: half a one fails there, before any
    message exists, and read as the model's own defect."""

    def test_the_responses_api_says_it_in_the_attached_body(self) -> None:
        body = {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}}

        assert failed_parse_refusal(_attached(body)) == "content_filter"

    def test_the_chat_completions_parse_says_it_by_its_own_type(self) -> None:
        assert failed_parse_refusal(openai.ContentFilterFinishReasonError()) == "content_filter"

    def test_langchain_s_own_refusal_names_the_reason_of_the_reply_it_carries(self) -> None:
        """From langchain-core 1.7.5 a structured output RAISES on a declined reply."""
        declined = _message(
            {"stop_reason": "refusal", "stop_details": {"type": "refusal", "category": "cyber"}}
        )

        assert failed_parse_refusal(ModelRefusalError(raw_message=declined)) == "cyber"

    def test_a_filter_the_openai_family_raises_as_a_refusal_keeps_its_reason(self) -> None:
        filtered = _message({"finish_reason": "content_filter"})
        raised = OpenAIRefusalError(
            "Model output was stopped by a content filter", raw_message=filtered
        )

        assert failed_parse_refusal(raised) == "content_filter"

    def test_a_refusal_that_carries_no_reply_is_a_bare_refusal(self) -> None:
        """The library said the model refused: no reply is needed to believe it."""
        assert failed_parse_refusal(ModelRefusalError()) == "refusal"
        assert failed_parse_refusal(ModelRefusalError(raw_message=_message())) == "refusal"

    @pytest.mark.parametrize(
        "error",
        [
            None,
            RuntimeError("anything"),
            _attached({"status": "completed", "incomplete_details": None}),
            _attached(
                {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
            ),
        ],
        ids=["none", "another_failure", "completed", "cut"],
    )
    def test_anything_else_is_no_refusal(self, error: Exception | None) -> None:
        assert failed_parse_refusal(error) is None


class TestDoubtNeverInventsARefusal:
    @pytest.mark.parametrize(
        "metadata",
        [
            {"stop_reason": "end_turn"},
            {"stop_reason": "max_tokens"},
            {"finish_reason": "stop"},
            {"finish_reason": "length"},
            {"finish_reason": "STOP"},
            # « All other reasons »: Google does not say whether the text is whole.
            {"finish_reason": "OTHER"},
            {"status": "completed"},
            {"status": "incomplete"},
            {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
            {"prompt_feedback": None},
            {"prompt_feedback": {"block_reason": None}},
            {"prompt_feedback": {"block_reason": 0}},
            {"prompt_feedback": {"block_reason": BlockedReason.BLOCKED_REASON_UNSPECIFIED}},
            {},
        ],
    )
    def test_an_ordinary_stop_is_no_refusal(self, metadata: dict[str, Any]) -> None:
        assert provider_refusal(_message(metadata)) is None

    @pytest.mark.parametrize(
        "content",
        [
            [{"type": "text", "text": "Whole"}],
            [{"type": "refusal", "refusal": ""}],
            [{"type": "refusal"}],
            ["Whole"],
            [],
        ],
    )
    def test_ordinary_blocks_are_no_refusal(self, content: list[Any]) -> None:
        assert provider_refusal(AIMessage(content=content)) is None

    def test_an_empty_refusal_field_is_no_refusal(self) -> None:
        """The DeepSeek messages of production carry ``refusal: None`` on every answer."""
        assert provider_refusal(_message({"finish_reason": "stop"}, refusal=None)) is None

    @pytest.mark.parametrize("value", [None, "text", 3, object()])
    def test_anything_that_is_not_a_message_is_no_refusal(self, value: Any) -> None:
        assert provider_refusal(value) is None
