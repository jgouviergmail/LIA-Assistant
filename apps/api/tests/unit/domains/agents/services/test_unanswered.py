"""An answer the model did not write is said, never shown as an empty success.

ADR-303 amendment 2026-11-24: six morning routines of ten « succeeded » with
nothing in the chat — the answering model's provider had declined each answer,
and the response node passed the empty content on.
"""

from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from src.core.i18n_unanswered import UNANSWERED_MESSAGES, unanswered_message
from src.domains.agents.nodes.response_node import response_node
from src.domains.agents.prompts import get_error_fallback_message
from src.domains.agents.services.answer_annotations import attach_answer_annotations_to_done
from src.domains.agents.services.unanswered import (
    DONE_KEY,
    attach_unanswered_to_done,
    failed_answer,
    settled_answer,
)
from tests.unit.domains.agents.nodes.test_draft_fast_path_extractions import (  # noqa: F401
    _config,
    _patch_collaborators,
    _run_context,
    _state,
)

pytestmark = pytest.mark.unit

REFUSED = AIMessage(
    content=[],
    response_metadata={
        "model_provider": "anthropic",
        "model_name": "claude-haiku-5-5",
        "stop_reason": "refusal",
        "stop_details": {"type": "refusal", "category": "reasoning_extraction"},
    },
)


def _declared(run_id: str) -> object:
    done: dict[str, object] = {}
    attach_unanswered_to_done(done, run_id)
    return done.get(DONE_KEY)


class TestWhatIsAnAnswer:
    @staticmethod
    def _settled(message: AIMessage, run_id: str, language: str = "fr") -> str:
        text = message.content if isinstance(message.content, str) else ""
        return settled_answer(message, text, run_id=run_id, language=language)

    def test_an_answer_is_kept_as_it_is(self) -> None:
        text = "Demain à Lyon : 12 °C."

        assert settled_answer(AIMessage(content=text), text, run_id="r-ok", language="fr") is text
        assert _declared("r-ok") is None

    def test_a_call_is_never_judged_an_empty_answer(self) -> None:
        call = AIMessage(content="", tool_calls=[{"id": "c1", "name": "x", "args": {}}])

        assert self._settled(call, "r-call") == ""
        assert _declared("r-call") is None

    def test_a_refusal_is_said_in_the_persons_language_and_declared(self) -> None:
        assert self._settled(REFUSED, "r-refused") == unanswered_message("refused", "fr")
        assert _declared("r-refused") == "reasoning_extraction"

    def test_a_refusal_after_a_few_words_is_still_a_refusal(self) -> None:
        """Measured on 2026-11-24: one refusal arrived after 16 characters, a cut."""
        cut = REFUSED.model_copy(update={"content": "Voici le résumé"})

        assert self._settled(cut, "r-cut", "en") == unanswered_message("refused", "en")

    @pytest.mark.parametrize("blank", ["", "\n", "  \n\t"])
    def test_a_reply_with_no_text_is_said_as_empty(self, blank: str) -> None:
        said = settled_answer(AIMessage(content=blank), blank, run_id="r-empty", language="de")

        assert said == unanswered_message("empty", "de")
        assert _declared("r-empty") == "empty"

    def test_the_declaration_is_taken_once(self) -> None:
        self._settled(REFUSED, "r-once")

        assert _declared("r-once") == "reasoning_extraction"
        assert _declared("r-once") is None

    def test_an_answer_drops_what_an_earlier_attempt_declared(self) -> None:
        """Every attempt of a run carries its id: the attempt that answered decides."""
        self._settled(REFUSED, "r-retry")
        text = "Voici la réponse."

        settled_answer(AIMessage(content=text), text, run_id="r-retry", language="fr")

        assert _declared("r-retry") is None


class TestTheNodesOwnFallbacks:
    def test_a_timeout_keeps_its_apology_and_is_declared(self) -> None:
        answer = failed_answer("r-timeout", "TimeoutError", "fr")

        assert answer.content == get_error_fallback_message("TimeoutError", language="fr")
        assert _declared("r-timeout") == "timeout"

    def test_an_error_keeps_its_apology_and_is_declared(self) -> None:
        answer = failed_answer("r-error", "KeyError", "it")

        assert answer.content == get_error_fallback_message("KeyError", language="it")
        assert _declared("r-error") == "error"


def test_the_done_seam_carries_the_declaration() -> None:
    """Through the one function the stream calls, beside tone and « nothing new »."""
    settled_answer(REFUSED, "", run_id="r-seam", language="fr")
    done: dict[str, object] = {}

    attach_answer_annotations_to_done(done, "r-seam")

    assert done[DONE_KEY] == "reasoning_extraction"


def test_every_language_says_both_cases() -> None:
    assert set(UNANSWERED_MESSAGES) == {"en", "fr", "de", "es", "it", "zh-CN"}
    assert all(set(table) == {"refused", "empty"} for table in UNANSWERED_MESSAGES.values())


class TestTheRealResponseNode:
    """The response node, its heavy collaborators neutralised, its chain answering."""

    @pytest.mark.parametrize(
        "returned",
        [REFUSED, REFUSED.model_copy(update={"content": "Voici le déb"}), AIMessage(content="\n")],
        ids=["refused", "refused_after_a_few_words", "blank"],
    )
    async def test_the_sentence_replaces_what_the_stream_showed(self, returned: AIMessage) -> None:
        """The changed text is the node's replacement: a cut or a blank the stream
        already showed is replaced on screen, and the thread keeps the sentence."""
        with ExitStack() as stack:
            mocks = _patch_collaborators(stack)
            mocks["chain"].ainvoke = AsyncMock(return_value=returned)
            update = await response_node(_state(None), _config())

        sentences = {text for table in UNANSWERED_MESSAGES.values() for text in table.values()}
        answer = str(update["messages"][-1].content)
        assert any(sentence in answer for sentence in sentences)
        assert update["content_final_replacement"] == update["messages"][-1].content
        assert _declared("test-run") is not None

    async def test_an_answer_is_left_alone(self) -> None:
        with ExitStack() as stack:
            _patch_collaborators(stack)
            update = await response_node(_state(None), _config())

        assert "ok" in str(update["messages"][-1].content)
        assert _declared("test-run") is None
