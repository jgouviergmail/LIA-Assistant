"""
Heartbeat LLM prompts and decision/generation functions.

Two-phase approach:
1. Decision (structured output): LLM evaluates context and decides skip/notify
2. Message Generation: LLM rewrites the draft with user personality and language
"""

from __future__ import annotations

from contextlib import suppress
from datetime import UTC, datetime, tzinfo
from time import time
from uuid import UUID, uuid4

import structlog
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from src.core.config import get_settings
from src.core.i18n import get_language_name
from src.core.llm_usage import LLMBillingRecord
from src.core.prompt_store import read_prompt_file
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.heartbeat.departure import SOURCE_LABEL
from src.domains.heartbeat.opening import conversation_section
from src.domains.heartbeat.prompt_lines import heartbeat_lines
from src.domains.heartbeat.schemas import (
    HeartbeatContext,
    HeartbeatDecision,
    HeartbeatOutcome,
    withhold_background_alone,
    withhold_low_priority,
)
from src.domains.heartbeat.sms_context import sms_decision_allowed, sms_owner_matches
from src.domains.shared.conversation_opening import ConversationReading, no_conversation
from src.domains.sms.summary import sms_signal_current
from src.infrastructure.cache.pricing_cache import capture_pricing_snapshot
from src.infrastructure.llm.answer_text import answered_text, unanswered_reason
from src.infrastructure.llm.message_view import present_label
from src.infrastructure.llm.token_capture import TokenCaptureHandler
from src.infrastructure.llm.usage_metadata import model_name_of
from src.infrastructure.owner_identity import owner_identity_block

logger = structlog.get_logger(__name__)


def build_decision_user_prompt(context: HeartbeatContext, *, work: bool = False) -> str:
    """Build the user prompt for the decision LLM call.

    Args:
        context: Aggregated context from all sources.
        work: Whether a work follows the decision (``heartbeat/work``): the subjects it
            looked into lately are then shown too.

    Returns:
        Formatted user prompt string.
    """
    # Three anti-redundancy blocks (own heartbeats, interest notifications,
    # other proactive surfaces — P10); an empty summary reads as the store's
    # « none » line rather than a blank the model could misread.
    none = heartbeat_lines()["none_sent_recently"]
    recent = {
        "context": context.to_prompt_context(),
        "recent_heartbeats": context.recent_heartbeats_summary or none,
        "recent_interests": context.recent_interest_notifications_summary or none,
        "recent_other": context.recent_other_notifications_summary or none,
    }
    if not work:
        return read_prompt_file("heartbeat_decision_user_prompt").format(**recent)
    return read_prompt_file("heartbeat_decision_work_user_prompt").format(
        recent_worked=context.recent_worked_summary or none, **recent
    )


def decision_messages(
    context: HeartbeatContext, user_language: str, *, work: bool = False
) -> list[BaseMessage]:
    """The two messages a decision is asked with: the versioned rules, then the context.

    One assembly for the decision and for whoever measures it
    (``scripts/heartbeat/measure_decisions``): a bench that rebuilt the request
    would measure its own copy.

    Args:
        context: Aggregated context from all sources.
        user_language: The person's language code.
        work: Whether a work follows the decision: its rules say so, and what to brief it
            with instead of an offer (``heartbeat_decision_work_prompt``).

    Returns:
        The system message, then the human one.
    """
    rules = "heartbeat_decision_work_prompt" if work else "heartbeat_decision_prompt"
    system_prompt = read_prompt_file(rules).format(
        user_language=get_language_name(user_language),
    )
    # The context is the person's own mail and agenda: read knowing whose (ADR-412).
    if told := owner_identity_block(context.owner_identity):
        system_prompt = f"{system_prompt}\n\n{told}"
    return [
        SystemMessage(content=system_prompt),
        HumanMessage(content=build_decision_user_prompt(context, work=work)),
    ]


#: Why a notification of a pass admitted while the person writes was skipped:
#: technical English, read by no model.
_WRITING_WITHHELD = "Admitted while the user writes, for the departure advice alone: withheld."


def withhold_beyond_departure(
    decision: HeartbeatDecision, *, departure_only: bool
) -> HeartbeatDecision:
    """Hold a pass admitted past the activity cooldown to what admitted it.

    The person is writing to LIA, and the pass ran only because a departure
    advice was due (``proactive/admission``). The context says so
    (``writing_now``) and the code holds it (ADR-284): a notification that does
    not tell the advice is not sent — whatever else it cites alongside.

    Args:
        decision: What the model decided.
        departure_only: Whether the pass was admitted for the advice alone.

    Returns:
        The decision as it was, or a skip in its place.
    """
    if not departure_only or decision.action != "notify" or SOURCE_LABEL in decision.sources_used:
        return decision
    return HeartbeatDecision.withheld(_WRITING_WITHHELD, HeartbeatOutcome.WITHHELD_WHILE_WRITING)


def held_to_the_floors(decision: HeartbeatDecision, context: HeartbeatContext) -> HeartbeatDecision:
    """What the model decided, held to every rule the code enforces on it.

    One chain for the decision door and for whoever measures it
    (``scripts/heartbeat/measure_decisions``): a bench that applied its own copy would
    measure a door that does not exist. The first floor that withholds names the outcome:
    a notification its author rated low, one resting on background sources alone, one that
    does not tell the advice a pass was admitted for.

    Args:
        decision: The model's answer.
        context: What the decision was shown: the interests it may be centred on, and
            whether the pass was admitted for the departure advice alone.

    Returns:
        The decision as it was, or the skip a floor put in its place.
    """
    topics = {str(interest.get("topic")) for interest in context.trending_interests or ()}
    return withhold_beyond_departure(
        withhold_background_alone(withhold_low_priority(decision), interest_topics=topics),
        departure_only=context.departure_only,
    )


def render_verified_facts(facts_block: str) -> str:
    """The ADR-135 verified-facts contract appended to an interest heartbeat.

    Args:
        facts_block: The fresh facts, one per line.

    Returns:
        The block from ``heartbeat_verified_facts_prompt``.
    """
    return read_prompt_file("heartbeat_verified_facts_prompt").format(facts_block=facts_block)


async def get_heartbeat_decision(
    context: HeartbeatContext,
    user_language: str,
    *,
    user_id: UUID | None = None,
    work: bool = False,
) -> tuple[HeartbeatDecision, int, int, int, int, tuple[LLMBillingRecord, ...]]:
    """Execute the LLM decision phase (structured output).

    Uses a cheap/fast model to evaluate context and decide skip/notify.
    Token usage is captured via a LangChain callback since
    get_structured_output() only returns the Pydantic model.

    Args:
        context: Aggregated HeartbeatContext.
        user_language: User's language code (e.g., "fr", "en").
        user_id: The account the decision is for.
        work: Whether a work follows the decision (``decision_messages``).

    Returns:
        Tuple of (decision, tokens_in, tokens_out, tokens_cache,
        tokens_cache_write) — the last the part of ``tokens_in`` Claude wrote
        to its prompt cache (ADR-306).
    """
    from langchain_core.runnables import RunnableConfig

    from src.core.llm_config_helper import get_llm_config_for_agent
    from src.infrastructure.llm import get_llm
    from src.infrastructure.llm.structured_output import get_structured_output

    if not sms_owner_matches(context.sms, user_id) or not await sms_signal_current(context.sms):
        return (
            HeartbeatDecision.withheld(
                "Source changed before decision.", HeartbeatOutcome.SOURCE_WITHDRAWN
            ),
            0,
            0,
            0,
            0,
            (),
        )
    llm = get_llm("heartbeat_decision")

    # Resolve provider for structured output (needs provider-specific logic)
    config = get_llm_config_for_agent(get_settings(), "heartbeat_decision")

    messages = decision_messages(context, user_language, work=work)

    # Use callback to capture tokens (get_structured_output returns only the model)
    model_name = model_name_of(llm) or config.model
    token_capture = TokenCaptureHandler(model_name)
    runnable_config = RunnableConfig(callbacks=[token_capture])

    from src.infrastructure.proactive.tracking import ambient_run_id, capture_spend_on_failure

    async with capture_spend_on_failure(
        token_capture,
        user_id=user_id,
        task_type="heartbeat",
        target_id="heartbeat_decision",
        model_name=model_name,
        source="proactive",
        run_id=ambient_run_id(),
    ):
        decision = await get_structured_output(
            llm=llm,
            messages=messages,
            schema=HeartbeatDecision,
            provider=config.provider,
            node_name="heartbeat_decision",
            config=runnable_config,
        )

    if not await sms_signal_current(context.sms) or not sms_decision_allowed(context, decision):
        decision = HeartbeatDecision.withheld(
            "Source changed or SMS selection was not actionable and grounded.",
            HeartbeatOutcome.SOURCE_WITHDRAWN,
        )
    decision = held_to_the_floors(decision, context)
    tokens_in = token_capture.tokens_in
    tokens_out = token_capture.tokens_out
    tokens_cache = token_capture.tokens_cache
    tokens_cache_write = token_capture.tokens_cache_write

    logger.info(
        "heartbeat_decision_result",
        action=decision.action,
        outcome=decision.outcome.value,
        reason_length=len(decision.reason),
        priority=decision.priority,
        sources_used=decision.sources_used,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
    )

    return (
        decision,
        tokens_in,
        tokens_out,
        tokens_cache,
        tokens_cache_write,
        token_capture.get_billing_records(model_name),
    )


def message_zone(context: HeartbeatContext) -> tzinfo | None:
    """The person's zone, the one the aggregation computed their local time in.

    Args:
        context: The aggregated heartbeat context.

    Returns:
        The zone, or None when the context carries no aware local time.
    """
    local = context.user_local_time
    if not isinstance(local, datetime) or local.tzinfo is None:
        return None
    return local.tzinfo


def message_clock(context: HeartbeatContext) -> tuple[str, str | None]:
    """The clock the message prompt is written against: the PERSON's.

    The decision prompt has always received the local time (``TIME: … 11:40``)
    while the message prompt received UTC — measured 2026-09-11: « Il est 9h43
    et il brille toujours par son absence » delivered at 11:43 Paris. The
    aggregator computes ``user_local_time`` for every context; a context
    without one (tests, a degraded aggregation) falls back to UTC, named.
    Written in the shape of the stamps the conversation is shown with, the zone
    named (ADR-381): the message reads its present and the exchanges on one clock.

    Args:
        context: The aggregated heartbeat context.

    Returns:
        ``(label, timezone_name)`` — the present, e.g. ``Fri 11 Sep 2026, 11:43
        (Europe/Paris)``, and the IANA name for the psyche block, or ``None``
        when only UTC is known.
    """
    zone = message_zone(context)
    if zone is None:
        return present_label(UTC), None
    return present_label(zone, context.user_local_time), str(zone)


async def profile_context(user_id: str | UUID | None, user_timezone: str | None) -> tuple[str, str]:
    """The person's psyche and journal portrait blocks, as a notification's writer reads them.

    Args:
        user_id: The person (no block read when None).
        user_timezone: Their IANA zone, for the psyche block.

    Returns:
        ``(psyche block, portrait block)``, each empty when it could not be read.
    """
    psyche_block = ""
    user_model_block = ""
    if user_id:
        # Psyche injection is best-effort
        with suppress(Exception):
            from src.domains.psyche.service import build_psyche_prompt_block

            psyche_block = await build_psyche_prompt_block(
                user_id=user_id, user_timezone=user_timezone
            )
        # Journal portrait injection is best-effort
        with suppress(Exception):
            from src.domains.journals.portrait_builder import (
                build_journal_user_model_block,
            )

            user_model_block = await build_journal_user_model_block(
                user_id=user_id, format="brief", flow="heartbeat"
            )

    return psyche_block, user_model_block


async def message_prompt(
    message_draft: str,
    context: HeartbeatContext,
    user_language: str,
    *,
    personality_instruction: str | None,
    user_id: str | UUID | None,
    facts_block: str | None,
    exchanges: tuple[Exchange, ...] | None,
) -> str:
    """The system prompt a notification is written with: the rules, then this person's data.

    One assembly for the writing and for whoever measures it: a bench that rebuilt the
    request would measure its own copy.

    Args:
        message_draft: Draft from the decision phase.
        context: The aggregated heartbeat context.
        user_language: User's language code.
        personality_instruction: Personality prompt instruction (the default one when None).
        user_id: User UUID for the psyche and portrait blocks (none read when None).
        facts_block: Verified facts for an interest-centered heartbeat (ADR-135).
        exchanges: Where the conversation stands (``heartbeat/opening``): none when there
            is nothing to open from, None when it could not be read.

    Returns:
        The rendered prompt: its static rules, the marker, then this call's data.
    """
    from src.domains.personalities.constants import default_personality_prompt

    current_dt, user_timezone = message_clock(context)
    psyche_block, user_model_block = await profile_context(user_id, user_timezone)
    system_prompt = read_prompt_file("heartbeat_message_prompt").format(
        personality_instruction=personality_instruction or default_personality_prompt(),
        language=get_language_name(user_language),
        current_datetime=current_dt,
        message_draft=message_draft,
        conversation_so_far=conversation_section(exchanges, message_zone(context) or UTC),
        psyche_context=psyche_block,
    )
    if user_model_block:
        system_prompt += "\n\n" + user_model_block
    if told := owner_identity_block(context.owner_identity):
        system_prompt += "\n\n" + told
    if facts_block:
        # ADR-135: real, fresh facts for an interest-centered heartbeat. The
        # contract is explicit so the model names concrete items instead of
        # producing another vague "have a look at ..." message.
        system_prompt += "\n\n" + render_verified_facts(facts_block)
    return system_prompt


async def generate_heartbeat_message(
    message_draft: str,
    context: HeartbeatContext,
    user_language: str,
    personality_instruction: str | None = None,
    user_id: str | UUID | None = None,
    facts_block: str | None = None,
    *,
    conversation: ConversationReading = no_conversation,
) -> tuple[str, int, int, int, int, tuple[LLMBillingRecord, ...]]:
    """Generate the final notification message (Phase 2).

    Rewrites the decision's message_draft with the user's personality
    and language preferences.

    Args:
        message_draft: Draft from the decision phase.
        context: HeartbeatContext (for additional context if needed).
        user_language: User's language code (e.g., "fr", "en").
        personality_instruction: Personality prompt instruction.
        user_id: User UUID for psyche context injection.
        facts_block: Verified facts fetched for an interest-centered heartbeat
            (ADR-135). When present, the message must be built on named items
            from it instead of staying vague.
        conversation: Where the conversation the message lands in stands
            (``heartbeat/opening``), read only once the message is about to be
            written; nothing for an urgent alert.

    Returns:
        Tuple of (message, tokens_in, tokens_out, tokens_cache,
        tokens_cache_write) — the last the part of ``tokens_in`` Claude wrote
        to its prompt cache (ADR-306).
    """
    from langchain_core.runnables import RunnableConfig

    from src.infrastructure.llm import get_llm
    from src.infrastructure.llm.invoke_helpers import invoke_with_instrumentation
    from src.infrastructure.proactive.tracking import ambient_run_id, capture_spend_on_failure

    # A source withdrawn before the writing: nothing is written, nor read for it.
    if not sms_owner_matches(context.sms, user_id) or not await sms_signal_current(context.sms):
        return "", 0, 0, 0, 0, ()

    # Read now, a message about to be written: reading it is a consultation of the
    # person's words, never one that serves nothing.
    exchanges = await conversation()
    system_prompt = await message_prompt(
        message_draft,
        context,
        user_language,
        personality_instruction=personality_instruction,
        user_id=user_id,
        facts_block=facts_block,
        exchanges=exchanges,
    )

    llm = get_llm("heartbeat_message")
    model_name = model_name_of(llm) or "unknown"
    started_at = time()
    pricing_snapshot = capture_pricing_snapshot()
    capture = TokenCaptureHandler(model_name)
    try:
        owner = UUID(str(user_id)) if user_id is not None else None
    except ValueError, TypeError:
        owner = None

    async with capture_spend_on_failure(
        capture,
        user_id=owner,
        task_type="heartbeat",
        target_id="heartbeat_message",
        model_name=model_name,
        source="proactive",
        run_id=ambient_run_id(),
    ):
        result = await invoke_with_instrumentation(
            llm=llm,
            llm_type="heartbeat_message_generation",
            messages=[
                SystemMessage(content=system_prompt),
                HumanMessage(content="Generate the notification message."),
            ],
            session_id=f"heartbeat_msg_{uuid4().hex[:8]}",
            user_id=str(owner) if owner is not None else "system",
            config=RunnableConfig(callbacks=[capture]),
        )
        capture.ensure_response_record(
            result, model_name=model_name, started_at=started_at, snapshot=pricing_snapshot
        )
        message = answered_text(result) if await sms_signal_current(context.sms) else ""
        logger.info(
            "heartbeat_message_generated",
            language=user_language,
            length=len(message),
            unanswered=unanswered_reason(result),
            exchanges_shown=len(exchanges or ()),
            conversation_unreadable=exchanges is None,
            tokens_in=capture.tokens_in,
            tokens_out=capture.tokens_out,
        )
        return (
            message.strip(),
            capture.tokens_in,
            capture.tokens_out,
            capture.tokens_cache,
            capture.tokens_cache_write,
            capture.get_billing_records(model_name),
        )
