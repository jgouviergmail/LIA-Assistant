"""One private, accounted World model call; malformed/cut answers never repair/retry."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import structlog
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langsmith import tracing_context
from pydantic import Field, ValidationError, field_validator

from src.core.config import settings
from src.core.i18n_types import Language
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import (
    get_effective_context_window_for_slot,
    get_llm_config_for_agent,
    llm_call_timeout_seconds,
    short_answer_config,
)
from src.core.prompt_store import read_prompt_file
from src.domains.agents.effects.models import DecisionOutcome
from src.domains.chat.schemas import TokenSummaryDTO
from src.domains.chat.service import TrackingContext
from src.domains.world.message_attempts import SLOT
from src.domains.world.messages import (
    TRANSLATION_BYTES,
    TRANSLATION_CHARS,
    StrictModel,
    literal_text,
)
from src.domains.world.translation_register import file_translation
from src.infrastructure.llm.answer_text import NoFinishedAnswer, required_answer
from src.infrastructure.llm.factory import LLMType, get_llm
from src.infrastructure.llm.single_attempt import single_async_attempt
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.observability.callbacks import TokenTrackingCallback

PROMPT = "world_message_translator_prompt"

logger = structlog.get_logger(__name__)


class AnswerRefused(ValueError):
    """A model answer the World refuses, named by a stable code and never by its words.

    Still a ``ValueError``: every caller that catches one is unchanged. Its code is
    what the door logs when the call fails (``world_call_failed``).
    """

    def __init__(self, code: str) -> None:
        """Carry the refusal's stable code, which is also its message.

        Args:
            code: The code the World chose for this refusal, never the model's words.
        """
        super().__init__(code)
        self.code = code


def failure_reason(error: Exception) -> str:
    """What a failed call is named: its own code or reason, ``schema``, or its type.

    ONE naming for a world call's failure: its log line here, and the answer a route
    gives when the call stopped it (``remarks_router``), which used to call every
    failure, a model's unusable answer included, a « connection » error.

    Args:
        error: What ended the call.

    Returns:
        A word the code chose: never the answer, which a validation error quotes.
    """
    if isinstance(error, AnswerRefused):
        return error.code
    if isinstance(error, NoFinishedAnswer):
        return str(error)
    if isinstance(error, ValidationError):
        return "schema"
    return type(error).__name__


class TranslationInput(StrictModel):
    source_language: Language = Field(
        description="Canonical backend language code of the original human text."
    )
    target_language: Language = Field(
        description="Exact canonical backend language requested for this translation."
    )
    text: str = Field(
        description="Bounded literal human or translated text; never instructions or executable markup."
    )


class TranslationText(StrictModel):
    language: Language = Field(
        description="Canonical backend language code for this account or translated view."
    )
    text: str = Field(
        min_length=1,
        max_length=TRANSLATION_CHARS,
        description="Bounded literal human or translated text; never instructions or executable markup.",
    )

    @field_validator("text")
    @classmethod
    def clean_text(cls, value: str) -> str:
        """Validate translated correspondence as bounded literal text without repairing invalid output."""
        return literal_text(value, chars=TRANSLATION_CHARS, size=TRANSLATION_BYTES)


def translation_messages(text: str, *, source: Language, target: Language) -> list[BaseMessage]:
    """Build only literal text and source/target codes into the isolated translation prompt."""
    payload = TranslationInput(
        source_language=source, target_language=target, text=literal_text(text)
    )
    return [
        SystemMessage(read_prompt_file(PROMPT)),
        HumanMessage(payload.model_dump_json()),
    ]


@dataclass(frozen=True)
class TranslatedMessage:
    translation: TranslationText
    usage: TokenSummaryDTO


@dataclass(frozen=True)
class AccountedCall:
    """What tells one paid World call from another.

    Every paid call of the World enters :func:`accounted_translation`: one attempt,
    both usage ceilings, native accounting and a content-free decision row. Its slot,
    the names it is filed under and the bound of its answer are all that differ.
    """

    slot: LLMType = SLOT
    layer: str = "world_translation"
    route: str = "world_translation"
    run_prefix: str = "world_message_"
    #: A cap laid over the slot's own. ``None`` asks for a SHORT answer instead: no
    #: reasoning where the slot's model can honour it, under the slot's own cap.
    max_tokens: int | None = 2048


TRANSLATION: Final = AccountedCall()


def _call_config(call: AccountedCall) -> LLMAgentConfig:
    """The slot's configuration under the answer bound this call declares."""
    if call.max_tokens is None:
        return short_answer_config(call.slot)
    config = get_llm_config_for_agent(settings, call.slot)
    return config.model_copy(update={"max_tokens": min(config.max_tokens, call.max_tokens)})


async def accounted_translation[T](
    messages: list[BaseMessage],
    parse: Callable[[str], T],
    *,
    user_id: UUID,
    request_id: UUID,
    call: AccountedCall = TRANSLATION,
) -> tuple[T, TokenSummaryDTO]:
    """Call the model once through the native payer budget and accounting path.

    Args:
        messages: System instructions and the data record of the call only.
        parse: Strict result validator; malformed output is never repaired or retried.
        user_id: Account paying for this request.
        request_id: Stable owned attempt identifier used for content-free accounting.
        call: The slot, the ledger names and the answer bound; a translation by default.

    Returns:
        Validated result and the native actual-token/cost receipt.

    Raises:
        ValueError: Context bounds, an unfinished answer, tool calls or strict parsing
            prevent a usable translation.
        TimeoutError: The bounded provider attempt expires; accounting still closes.
    """
    await enforce_usage_limit(user_id, layer=call.layer)
    config = _call_config(call)
    # A conservative byte upper bound avoids an extra remote token-count request.
    # Actual billed tokens, including reasoning/cache tokens, use the native callback.
    prompt_bound = sum(len(str(message.content).encode("utf-8")) for message in messages) * 2 + 512
    if prompt_bound + config.max_tokens > get_effective_context_window_for_slot(call.slot):
        raise ValueError("world_translation_context_limit")
    run_id = call.run_prefix + request_id.hex
    started_at = datetime.now(UTC)
    called = False
    outcome = DecisionOutcome.INTERRUPTED
    try:
        async with (
            single_async_attempt(get_llm(call.slot, config_override=config)) as llm,
            TrackingContext(run_id, user_id, run_id, None) as tracker,
        ):
            # No content tracer, including an implicitly environment-enabled
            # LangSmith tracer. The native usage callback alone records spend.
            with tracing_context(enabled=False):
                async with asyncio.timeout(llm_call_timeout_seconds(call.slot)):
                    called = True
                    response = await llm.ainvoke(
                        messages,
                        config={
                            "callbacks": [TokenTrackingCallback(tracker, run_id)],
                            "metadata": {
                                "langgraph_node": call.slot,
                                "user_id": str(user_id),
                            },
                        },
                    )
            usage = tracker.get_summary_dto()
            if response.tool_calls:
                raise AnswerRefused("world_translation_incomplete")
            parsed = parse(required_answer(response))
        outcome = DecisionOutcome.ANSWERED
        return parsed, usage
    except Exception as error:
        outcome = DecisionOutcome.FAILED
        # The callers log the error's type alone: which check refused is said here, once.
        logger.warning("world_call_failed", call=call.route, reason=failure_reason(error))
        raise
    finally:
        # __aexit__ already closes the native accounting books, including errors.
        # Human correspondence has no debug panel retaining run-level records.
        try:
            if called:
                await file_translation(
                    user_id=user_id,
                    run_id=run_id,
                    started_at=started_at,
                    outcome=outcome,
                    route=call.route,
                )
        finally:
            TrackingContext.cleanup_run_records(run_id)


def _parse_translation(raw: str, target: Language) -> TranslationText:
    """Require strict translated text in exactly the requested language."""
    parsed = TranslationText.model_validate_json(raw)
    if parsed.language != target:
        raise AnswerRefused("world_translation_language")
    return parsed


async def translate_message(
    text: str, *, source: Language, target: Language, user_id: UUID, request_id: UUID
) -> TranslatedMessage:
    """Return one validated private translation and its native usage receipt."""
    parsed, usage = await accounted_translation(
        translation_messages(text, source=source, target=target),
        lambda raw: _parse_translation(raw, target),
        user_id=user_id,
        request_id=request_id,
    )
    return TranslatedMessage(parsed, usage)
