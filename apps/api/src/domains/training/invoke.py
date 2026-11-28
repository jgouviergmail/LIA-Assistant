"""One native model call on an immutable slot snapshot, without graph or tool access."""

import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import NamedTuple
from uuid import UUID

import structlog
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langsmith import tracing_context

from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import llm_call_timeout_seconds, resolve_context_window_for_slot
from src.core.llm_utils import resolve_priced_name
from src.domains.chat.service import TrackingContext
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.training.errors import InvocationRefused, TrainingFailure
from src.domains.training.evidence import ActorReply
from src.domains.training.executions import Producer, TrainingExecutions
from src.domains.training.features import TrainingAnswer, TrainingPolicy, training_policy
from src.domains.training.history_window import fit_written, reference_tokens, report_estimate
from src.domains.training.partner_language import require_partner_language
from src.domains.training.schemas import AttemptContent
from src.domains.training.types import TrainingSlot
from src.infrastructure.cache.pricing_cache import PricingCacheData, capture_pricing_snapshot
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.output_truncation import is_output_truncated
from src.infrastructure.llm.providers.adapter import configured_api_key
from src.infrastructure.llm.single_attempt import single_async_attempt
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.llm.usage_metadata import model_name_of_response, tokens_from_response
from src.infrastructure.observability.callbacks import TokenTrackingCallback

logger = structlog.get_logger(__name__)


@dataclass
class InvocationFacts:
    """Known accounting survives invalid output and cancellation; missing usage is never zero."""

    usage_known: bool = False
    failure_code: TrainingFailure | None = None
    #: How many of the earliest turns the call was sent without: what its window could not hold.
    omitted_turns: int = 0


def _priced(model: str, snapshot: PricingCacheData) -> bool:
    """A declared zero tariff is valid; an unknown tariff is not a free call."""
    name = resolve_priced_name(model, lambda key: key in snapshot.models)
    return (
        name is not None
        and snapshot.models[name].pricing_unit == "per_1m_tokens"
        and snapshot.usd_eur_rate > 0
    )


def _configured_model(
    slot: TrainingSlot, config: LLMAgentConfig
) -> tuple[BaseChatModel, PricingCacheData]:
    """Resolve native configuration without a provider call; placeholders never become an offer."""
    if not configured_api_key(config.provider):
        raise InvocationRefused("training_configuration_unavailable")
    pricing = capture_pricing_snapshot()
    if not _priced(config.model, pricing):
        raise InvocationRefused("training_pricing_unavailable")
    return get_llm(slot, config_override=config), pricing


async def configuration_refusal(
    slot: TrainingSlot, config: LLMAgentConfig
) -> TrainingFailure | None:
    """Inspect the actual native adapter, tariff and credential without invoking it.

    A borrowed adapter is released on this loop exactly as at execution. This
    is configuration feasibility, never evidence that a provider answered.
    """
    try:
        llm, _ = _configured_model(slot, config)
        async with single_async_attempt(llm):
            return None
    except InvocationRefused as error:
        return error.code
    except ValueError:
        return "training_configuration_unavailable"


async def invoke(
    producer: Producer,
    tracker: TrackingContext,
    facts: InvocationFacts,
    language: str,
    purpose: str,
    snapshot: LLMAgentConfig,
    *,
    user_id: UUID,
) -> TrainingAnswer:
    """Check both native spend ceilings and send one raw provider invocation.

    No database session spans transport work. The durable send mark precedes the
    invocation; a lost answer is never rescued with another model call.
    """
    if user_id != producer.owner or tracker.user_id != user_id:
        raise ValueError("training_billing_owner_mismatch")
    policy = training_policy(producer.feature)
    slot = policy.slot_for(purpose)
    await enforce_usage_limit(user_id, layer=slot)
    config = snapshot.model_copy(deep=True)
    window = resolve_context_window_for_slot(slot, snapshot=config).tokens
    timeout = llm_call_timeout_seconds(slot, snapshot=config)
    with tracing_context(enabled=False):
        async with AsyncExitStack() as clients:
            try:
                model, pricing = _configured_model(slot, config)
                llm = await clients.enter_async_context(single_async_attempt(model))
            except InvocationRefused:
                raise
            except ValueError as error:
                raise InvocationRefused("training_configuration_unavailable") from error
            async with consultation_collector(producer.run_id):
                async with get_db_context() as db:
                    dispatch = await TrainingExecutions(db).dispatch(producer, send=False)
            if dispatch.purpose != purpose:
                raise ValueError("training_model_role_changed")
            prompt = await asyncio.to_thread(
                _fitted_messages,
                policy,
                purpose,
                dispatch.content,
                language,
                window - config.max_tokens,
            )
            if prompt is None:
                raise InvocationRefused("training_context_limit")
            facts.omitted_turns = prompt.omitted
            callback = TokenTrackingCallback(tracker, producer.run_id, pricing_snapshot=pricing)
            async with get_db_context() as db:
                await TrainingExecutions(db).dispatch(producer)
            async with asyncio.timeout(timeout):
                response = await llm.ainvoke(
                    prompt.messages,
                    config={
                        "callbacks": [callback],
                        "metadata": {
                            "langgraph_node": slot,
                            "llm_type": slot,
                            "user_id": str(user_id),
                            "run_id": producer.run_id,
                        },
                    },
                )
            report_estimate(purpose, prompt.reference_tokens, response)
            answer = read_answer(
                response, facts, purpose, config.model, pricing, policy, dispatch.content
            )
            await _held_to_target(answer, dispatch.content)
            return answer


class _Prompt(NamedTuple):
    """What a call sends: its messages, the turns they leave out, their reference tokens."""

    messages: list[SystemMessage | HumanMessage]
    omitted: int
    reference_tokens: int


def _fitted_messages(
    policy: TrainingPolicy, call_kind: str, content: AttemptContent, language: str, room: int
) -> _Prompt | None:
    """The call's messages with the latest turns as far back as the window holds.

    Only what the window cannot hold is left out, and the call is told so (``history_window``).
    Run off the event loop: rendering and counting a long conversation is CPU work.
    """
    turns = len(policy.dialogue(content.evidence))
    fitted = fit_written(
        lambda omitted: policy.messages_for(call_kind, content, language, omitted=omitted),
        turns,
        room,
    )
    if fitted is None:
        return None
    if fitted.omitted:
        # Facts only: how many turns, never their words.
        logger.info(
            "training_history_windowed",
            call_kind=call_kind,
            omitted_turns=fitted.omitted,
            history_turns=turns,
            room_tokens=room,
        )
    return _Prompt(fitted.rendered, fitted.omitted, reference_tokens(fitted.rendered))


async def _held_to_target(answer: TrainingAnswer, content: AttemptContent) -> None:
    """A language partner's words must be in the practised language, checked offline."""
    profile = content.preparation.immersion
    if isinstance(answer, ActorReply) and profile is not None:
        await asyncio.to_thread(require_partner_language, answer.text, profile.language)


def read_answer(
    response: AIMessage,
    facts: InvocationFacts,
    purpose: str,
    model: str,
    pricing: PricingCacheData,
    policy: TrainingPolicy,
    content: AttemptContent,
) -> TrainingAnswer:
    """Record observed usage before refusing a truncated, tool-bearing or malformed reply.

    Raises:
        InvocationRefused: A truncated or tool-bearing reply, or one outside its contract.
    """
    facts.usage_known = not tokens_from_response(response).is_empty and _priced(
        model_name_of_response(response) or model, pricing
    )
    if is_output_truncated(response) or response.tool_calls:
        raise InvocationRefused("training_incomplete_answer")
    return policy.read_answer(purpose, coerce_content_to_text(response.content), content)
