"""One reading of « the provider declined to answer » (ADR-303 amendment 2026-11-24).

Each fixture is the shape the installed adapter leaves on the message, read the
way ``test_output_truncation`` reads a budget stop.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage

from src.infrastructure.llm.output_refusal import REFUSAL_REASONS, provider_refusal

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

    @pytest.mark.parametrize(
        "finish", ["SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY"]
    )
    def test_a_gemini_safety_stop(self, finish: str) -> None:
        assert provider_refusal(_message({"finish_reason": finish})) == "safety"

    def test_every_reason_is_declared(self) -> None:
        answered = {
            provider_refusal(_message({"stop_reason": "refusal"})),
            provider_refusal(_message({"finish_reason": "content_filter"})),
            provider_refusal(_message({"finish_reason": "SAFETY"})),
        }

        assert answered <= REFUSAL_REASONS


class TestDoubtNeverInventsARefusal:
    @pytest.mark.parametrize(
        "metadata",
        [
            {"stop_reason": "end_turn"},
            {"stop_reason": "max_tokens"},
            {"finish_reason": "stop"},
            {"finish_reason": "length"},
            {"finish_reason": "STOP"},
            {},
        ],
    )
    def test_an_ordinary_stop_is_no_refusal(self, metadata: dict[str, Any]) -> None:
        assert provider_refusal(_message(metadata)) is None

    def test_an_empty_refusal_field_is_no_refusal(self) -> None:
        """The DeepSeek messages of production carry ``refusal: None`` on every answer."""
        assert provider_refusal(_message({"finish_reason": "stop"}, refusal=None)) is None

    @pytest.mark.parametrize("value", [None, "text", 3, object()])
    def test_anything_that_is_not_a_message_is_no_refusal(self, value: Any) -> None:
        assert provider_refusal(value) is None
