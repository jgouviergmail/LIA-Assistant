"""Pages read by the ``document_ocr`` slot, one call per page (owner request 2026-11-26).

The model is a double at the one seam the module calls (``invoke_with_instrumentation``): what
is judged is the module's reading of each answer — kept in page order, a failed call told from a
refused answer, a ceiling skipping the rest, the caller's config and the reader's language on every
call — never a provider's behaviour.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from src.core.exceptions import UsageLimitExceededError
from src.domains.document_ocr import transcription
from src.domains.document_ocr.pages import PageImage
from src.domains.document_ocr.transcription import OcrOutcome, transcribe_pages
from tests.helpers.model_answers import cut, declined, in_blocks, wordless

pytestmark = pytest.mark.unit

PAGES = [PageImage(number, f"png-{number}".encode()) for number in (1, 2, 3)]


class _Model:
    """Answers each page by its picture: a text, a failure, a cut or an empty answer."""

    def __init__(self, answers: dict[bytes, Any]) -> None:
        self.answers = answers
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, llm: object, llm_type: str, *, messages: Any, **kwargs: Any) -> Any:
        (message,) = messages
        picture = message.content[1]["image_url"]["url"]
        page = next(key for key in self.answers if key.decode() in _decoded(picture))
        self.calls.append({"llm_type": llm_type, "message": message, **kwargs})
        answer = self.answers[page]
        if isinstance(answer, BaseException):
            raise answer
        return answer


def _decoded(data_url: str) -> str:
    import base64

    return base64.b64decode(data_url.split(",", 1)[1]).decode()


@pytest.fixture
def blocked() -> Iterator[MagicMock]:
    with (
        patch.object(transcription, "spend_blocked", return_value=False) as spend,
        patch.object(transcription, "get_llm", return_value=MagicMock()),
    ):
        yield spend


async def _read(model: _Model, **kwargs: Any) -> OcrOutcome:
    with patch.object(transcription, "invoke_with_instrumentation", model):
        return await transcribe_pages(
            PAGES,
            user_id=kwargs.get("user_id", uuid4()),
            language=kwargs.get("language", "fr"),
            config=kwargs.get("config"),
        )


async def test_every_page_is_read_and_kept_in_page_order(blocked: MagicMock) -> None:
    model = _Model(
        {b"png-1": AIMessage("one"), b"png-2": AIMessage("two"), b"png-3": AIMessage("three")}
    )
    outcome = await _read(model)
    assert outcome.texts == {1: "one", 2: "two", 3: "three"}
    assert outcome.text() == "one\n\ntwo\n\nthree"
    assert (outcome.failed, outcome.refused, outcome.skipped_quota) == ((), (), False)


async def test_a_failed_call_is_told_from_a_refused_answer(blocked: MagicMock) -> None:
    """A provider that raised may answer later; an answer cut at its budget would be cut again."""
    model = _Model(
        {b"png-1": AIMessage("one"), b"png-2": RuntimeError("provider down"), b"png-3": cut("thr")}
    )
    outcome = await _read(model)
    assert outcome.texts == {1: "one"}
    assert outcome.failed == (2,)
    assert outcome.refused == (3,)


async def test_a_page_the_provider_declined_is_refused_with_the_words_it_had(
    blocked: MagicMock,
) -> None:
    """Indexed, or read back in a turn, those words would pass for the whole page."""
    model = _Model({b"png-1": in_blocks("one"), b"png-2": declined(), b"png-3": wordless()})
    outcome = await _read(model)
    assert outcome.texts == {1: "one"}
    assert (outcome.failed, outcome.refused) == ((), (2, 3))


async def test_an_empty_answer_is_refused(blocked: MagicMock) -> None:
    model = _Model({b"png-1": AIMessage("  "), b"png-2": AIMessage("two"), b"png-3": AIMessage("")})
    outcome = await _read(model)
    assert outcome.texts == {2: "two"}
    assert outcome.refused == (1, 3)


async def test_a_ceiling_reached_before_reading_asks_nothing(blocked: MagicMock) -> None:
    blocked.return_value = True
    model = _Model({})
    outcome = await _read(model)
    assert outcome.skipped_quota
    assert model.calls == []


async def test_a_ceiling_met_on_the_way_skips_the_rest(blocked: MagicMock) -> None:
    model = _Model(
        {
            b"png-1": UsageLimitExceededError(limit_name="day"),
            b"png-2": UsageLimitExceededError(limit_name="day"),
            b"png-3": UsageLimitExceededError(limit_name="day"),
        }
    )
    outcome = await _read(model)
    assert outcome.skipped_quota
    assert outcome.texts == {}


async def test_every_call_carries_the_callers_config_and_the_readers_language(
    blocked: MagicMock,
) -> None:
    config = RunnableConfig(callbacks=[])
    user_id = uuid4()
    model = _Model({key: AIMessage("x") for key in (b"png-1", b"png-2", b"png-3")})
    await _read(model, config=config, user_id=user_id, language="de")
    assert len(model.calls) == 3
    for call in model.calls:
        assert call["llm_type"] == "document_ocr"
        assert call["config"] is config
        assert call["user_id"] == str(user_id)
        prompt = call["message"].content[0]["text"]
        assert "German" in prompt or "Deutsch" in prompt
        assert "{language_name}" not in prompt


async def test_no_page_asks_nothing() -> None:
    assert await transcribe_pages([], user_id=None, language="en", config=None) == OcrOutcome()
