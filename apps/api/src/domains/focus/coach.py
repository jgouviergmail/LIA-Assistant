"""One isolated native model invocation, with an immutable slot and tariff snapshot."""

import asyncio
import json
from dataclasses import dataclass
from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langsmith import tracing_context

from src.core.config import settings
from src.core.constants import FOCUS_COACH_SLOT
from src.core.i18n import resolve_language
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import (
    get_llm_config_for_agent,
    llm_call_timeout_seconds,
    resolve_context_window_for_slot,
)
from src.core.llm_utils import resolve_priced_name
from src.core.prompt_store import read_prompt_file
from src.domains.chat.service import TrackingContext
from src.domains.focus.attempt_schemas import CoachAnswer
from src.domains.focus.attempts import AttemptReservation, FocusAttempts
from src.domains.shared.consultation_sink import consultation_collector
from src.infrastructure.cache.pricing_cache import PricingCacheData, capture_pricing_snapshot
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.output_truncation import is_output_truncated
from src.infrastructure.llm.single_attempt import single_async_attempt
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.llm.usage_metadata import model_name_of_response, tokens_from_response
from src.infrastructure.observability.callbacks import TokenTrackingCallback


@dataclass
class InvocationFacts:
    """Only observed execution/accounting facts survive an exception or cancellation."""

    dispatched: bool = False
    usage_known: bool = False


def priced(model: str, snapshot: PricingCacheData) -> bool:
    """A declared zero price is valid; missing price, unit or exchange rate is not."""
    name = resolve_priced_name(model, lambda key: key in snapshot.models)
    return (
        name is not None
        and snapshot.models[name].pricing_unit == "per_1m_tokens"
        and snapshot.usd_eur_rate > 0
    )


async def invoke_coach(
    reservation: AttemptReservation,
    tracker: TrackingContext,
    facts: InvocationFacts,
    language: str,
    *,
    user_id: UUID,
    config_snapshot: LLMAgentConfig | None = None,
) -> CoachAnswer:
    """Check both spend ceilings at the only model door and send one raw invocation."""
    if user_id != reservation.owner or tracker.user_id != user_id:
        raise ValueError("focus_billing_owner_mismatch")
    await enforce_usage_limit(user_id, layer=FOCUS_COACH_SLOT)
    config = (config_snapshot or get_llm_config_for_agent(settings, FOCUS_COACH_SLOT)).model_copy(
        deep=True
    )
    snapshot = capture_pricing_snapshot()
    if not priced(config.model, snapshot):
        raise ValueError("focus_pricing_unavailable")
    window = resolve_context_window_for_slot(FOCUS_COACH_SLOT, snapshot=config).tokens
    timeout = llm_call_timeout_seconds(FOCUS_COACH_SLOT, snapshot=config)
    # Validate the actual factory transport before the durable dispatch fence.
    with tracing_context(enabled=False):
        async with single_async_attempt(get_llm(FOCUS_COACH_SLOT, config_override=config)) as llm:
            async with consultation_collector(reservation.run_id):
                async with get_db_context() as db:
                    dispatch = await FocusAttempts(db).claim_dispatch(reservation, send=False)
            messages = [
                SystemMessage(read_prompt_file("focus_coach_prompt")),
                HumanMessage(
                    json.dumps(
                        {
                            "purpose": dispatch.purpose,
                            "language": resolve_language(language),
                            "selected_text": dispatch.selected_text,
                            "source_text": dispatch.source_text,
                        },
                        ensure_ascii=False,
                    )
                ),
            ]
            # Conservative local bound covers every instruction and selected source.
            bound = sum(len(str(message.content).encode("utf-8")) for message in messages) * 2 + 512
            if bound + config.max_tokens > window:
                raise ValueError("focus_context_limit")
            callback = TokenTrackingCallback(tracker, reservation.run_id, pricing_snapshot=snapshot)
            async with get_db_context() as db:
                await FocusAttempts(db).claim_dispatch(reservation)
            async with asyncio.timeout(timeout):
                facts.dispatched = True
                response = await llm.ainvoke(
                    messages,
                    config={
                        "callbacks": [callback],
                        "metadata": {
                            "langgraph_node": FOCUS_COACH_SLOT,
                            "llm_type": FOCUS_COACH_SLOT,
                            "user_id": str(reservation.owner),
                            "run_id": reservation.run_id,
                        },
                    },
                )
            return _read_answer(response, facts, config.model, snapshot)


def _read_answer(
    response: AIMessage, facts: InvocationFacts, model: str, snapshot: PricingCacheData
) -> CoachAnswer:
    """Retain observed billing facts even when the answer is incomplete or invalid."""
    returned_model = model_name_of_response(response)
    facts.usage_known = not tokens_from_response(response).is_empty and priced(
        returned_model or model, snapshot
    )
    if is_output_truncated(response) or response.tool_calls:
        raise ValueError("focus_incomplete_answer")
    return CoachAnswer.model_validate_json(coerce_content_to_text(response.content))
