"""Post-response background extractions (fire-and-forget side effects).

Extracted verbatim from ``response_node`` (file-size ratchet — a logical
file never grows): the six background extractions — long-term memory,
interests, open loops (P5, ADR-139), journal, psyche and the recurrence
ledger (P12, ADR-140) — all gated by the single ``is_automated_source`` flag
and each running under its own guard + graceful-degradation try/except. Pure
side effects after state_update; the node is unaffected observably.

Every decision is counted through ``post_response_extraction_scheduled_total``
(L1): a skipped extraction used to be a debug log nobody aggregated, which is
how two production defects stayed invisible.
"""

from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, Any

import structlog

from src.core.config import settings
from src.core.run_authority import track_graph_writer
from src.domains.agents.constants import STATE_KEY_MESSAGES
from src.domains.agents.context.runtime_context import (
    runtime_context_if_running,
    runtime_extraction_revision,
    runtime_user_id_str,
)
from src.domains.agents.nodes.react_context import last_user_text
from src.domains.agents.services.jev_psyche_appraisal import observe_psyche_appraisal
from src.domains.agents.services.memory_extractor import extract_memories_background
from src.domains.agents.services.open_loop_extractor import extract_open_loops_background
from src.domains.interests.services import extract_interests_background
from src.domains.proactive_discussions.reply_receipts import acknowledge_extracted_reply
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.llm.message_view import as_model_messages
from src.infrastructure.observability.metrics_extractions import (
    KIND_INTERESTS,
    KIND_JOURNAL,
    KIND_MEMORY,
    KIND_OPEN_LOOPS,
    KIND_PSYCHE,
    KIND_RECURRENCE,
    OUTCOME_AUTOMATED_SOURCE,
    OUTCOME_ERROR,
    OUTCOME_FEATURE_DISABLED,
    OUTCOME_NO_USER,
    OUTCOME_NOT_APPLICABLE,
    OUTCOME_SCHEDULED,
    OUTCOME_TRIVIAL,
    OUTCOME_USER_DISABLED,
    post_response_extraction_scheduled_total,
)

if TYPE_CHECKING:
    from langchain_core.messages import BaseMessage
    from langchain_core.runnables import RunnableConfig

    from src.domains.agents.models import MessagesState
    from src.domains.psyche.engine import PsycheAppraisal

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Extraction observability (metric label vocabulary)
# ---------------------------------------------------------------------------
# Every branch of the scheduler below emits exactly one (kind, outcome) pair, so
# a skipped extraction is countable instead of merely logged at debug level. The
# vocabulary lives with the counter (``metrics_extractions``), which exports every
# pair at zero from boot.
#
# Not every kind emits every outcome — the guards genuinely differ:
#   memory      : scheduled | automated_source | user_disabled | trivial | no_user | error
#   interests   : scheduled | automated_source | trivial | no_user | error
#   open_loops  : scheduled | automated_source | trivial | feature_disabled | no_user | error
#   journal     : scheduled | automated_source | user_disabled | trivial | no_user | error
#   psyche      : scheduled | automated_source | user_disabled | feature_disabled | trivial
#                 | no_user | error
#   recurrence  : scheduled | automated_source | trivial | feature_disabled
#                 | not_applicable | error
#
# `recurrence` deliberately has no `no_user`: its walrus guard has no else branch,
# and adding one would grow a CC-41 hotspot for an outcome the code never reached.


def _record_extraction(kind: str, outcome: str) -> None:
    """Count one extraction decision.

    Args:
        kind: Extraction subsystem; one of the ``KIND_*`` constants.
        outcome: Decision taken; one of the ``OUTCOME_*`` constants.
    """
    # Metrics emission is best-effort: an observability failure must never break
    # the response node (same contract as the rollback counter in
    # infrastructure/database/session.py).
    with suppress(Exception):
        post_response_extraction_scheduled_total.labels(kind=kind, outcome=outcome).inc()


def _record_either(kind: str, condition: bool, when_true: str, when_false: str) -> None:
    """Count a decision whose branch covers two distinct causes.

    Two guards below are disjunctions (``A or B``) that the scheduler cannot split
    without adding a branch to a CC-41 hotspot. The choice is resolved here instead,
    so the metric stays precise while the caller's complexity is unchanged.

    Args:
        kind: Extraction subsystem; one of the ``KIND_*`` constants.
        condition: Discriminator between the two causes.
        when_true: Outcome recorded when ``condition`` holds.
        when_false: Outcome recorded otherwise.
    """
    _record_extraction(kind, when_true if condition else when_false)


def _analyzer_intent(state: dict[str, Any]) -> str | None:
    """The analyzer's ``immediate_intent`` for this turn, or None.

    Read here rather than inline so the recurrence branch of the scheduler
    (a frozen complexity hotspot) gains no conditional for it.

    Args:
        state: LangGraph state dict.

    Returns:
        The intent as a string, or None when the analysis carries none.
    """
    from src.domains.agents.analysis.query_intelligence_helpers import get_qi_attr

    value = get_qi_attr(state, "immediate_intent", default=None)
    return str(value) if value else None


def _schedule_open_loop_extraction(
    config: RunnableConfig,
    run_id: str,
    model_messages: list[BaseMessage],
    conversation_id: str | None,
    *,
    is_automated_source: bool,
    user_msg_is_trivial: bool,
    user_timezone: str | None,
) -> None:
    """Admit, schedule and count the independent commitment extraction (ADR-139)."""
    try:
        if is_automated_source:
            _record_extraction(KIND_OPEN_LOOPS, OUTCOME_AUTOMATED_SOURCE)
            logger.debug("open_loop_extraction_skipped_automated_source", run_id=run_id)
        elif user_msg_is_trivial:
            _record_extraction(KIND_OPEN_LOOPS, OUTCOME_TRIVIAL)
            logger.debug("open_loop_extraction_skipped_trivial", run_id=run_id)
        elif not settings.open_loops_enabled:
            _record_extraction(KIND_OPEN_LOOPS, OUTCOME_FEATURE_DISABLED)
            logger.debug("open_loop_extraction_skipped_disabled", run_id=run_id)
        elif not (user_id := runtime_user_id_str(None)):
            _record_extraction(KIND_OPEN_LOOPS, OUTCOME_NO_USER)
            logger.debug("open_loop_extraction_skipped_no_user", run_id=run_id)
        else:
            thread_id = config.get("configurable", {}).get("thread_id", "unknown")
            assert conversation_id is not None
            safe_fire_and_forget(
                extract_open_loops_background(
                    user_id=user_id,
                    messages=model_messages,
                    session_id=conversation_id,
                    run_id=run_id,
                    user_timezone=user_timezone,
                ),
                name=f"open_loop_extraction_{user_id}_{thread_id[:8]}",
                run_id=run_id,
                independent_of_graph=True,
            )
            _record_extraction(KIND_OPEN_LOOPS, OUTCOME_SCHEDULED)
            logger.info(
                "open_loop_extraction_scheduled",
                run_id=run_id,
                user_id=user_id,
                thread_id=thread_id,
            )
    except (ValueError, KeyError, RuntimeError, AttributeError, ImportError, OSError) as e:
        _record_extraction(KIND_OPEN_LOOPS, OUTCOME_ERROR)
        logger.error(
            "open_loop_extraction_scheduling_failed",
            run_id=run_id,
            error_type=type(e).__name__,
            exc_info=True,
        )


def _schedule_appraisal_observation(
    state: MessagesState,
    user_id: str,
    run_id: str,
    final_content: str,
    appraisal: PsycheAppraisal | None,
) -> None:
    """Hold the self-report against an independent reading, in the background (ADR-325).

    Nothing is scheduled for an answer that declared no self-report.
    """
    if appraisal is None:
        return
    safe_fire_and_forget(
        observe_psyche_appraisal(
            user_id=user_id,
            run_id=run_id,
            person_message=last_user_text(state),
            assistant_answer=final_content,
            appraisal=appraisal,
            extraction_revision=runtime_extraction_revision(),
        ),
        name=f"psyche_appraisal_{user_id}_{run_id[:8]}",
        run_id=run_id,
        independent_of_graph=True,
    )


def _schedule_post_response_extractions(
    state: MessagesState,
    config: RunnableConfig,
    run_id: str,
    *,
    user_msg_is_trivial: bool,
    personality_instruction: str | None,
    user_message_embedding: Any,
    user_language: str,
    final_content: str,
    previous_journal_injected_ids: list[str],
    psyche_appraisal: Any,
    previous_journal_injected_revisions: dict[str, int] | None = None,
) -> None:
    """Schedule the six post-response background extractions (fire-and-forget).

    Extracted verbatim from ``response_node`` (behavior-preserving): long-term
    memory, interests, open loops, journal, psyche and the recurrence ledger are
    all gated by the single ``_is_automated_source`` flag (computed here from
    config, exactly as before) and each runs under its own guard +
    graceful-degradation try/except. The node is unaffected observably — these
    are pure side effects after state_update.

    Each branch records one ``(kind, outcome)`` pair; see the label vocabulary
    at module level for which outcomes a given kind can emit.

    Args:
        state: Graph state carrying the conversation messages.
        config: RunnableConfig holding the user id, thread id and feature flags.
        run_id: Current run identifier (metric/log correlation, task awaiting).
        user_msg_is_trivial: True when the user's message carries nothing to
            extract ("ok", "merci", an emoji) — every subsystem skips it.
        personality_instruction: Optional personality context for memory/journal.
        user_message_embedding: Pre-computed embedding shared by the consumers.
        user_language: User language for the interest/journal prompts.
        final_content: Assistant response text, consumed by journal extraction.
        previous_journal_injected_ids: Journal entries injected on the previous
            turn, for deferred self-evaluation (T → T+1, ADR-079).
        psyche_appraisal: Parsed self-report from the response, or None.
        previous_journal_injected_revisions: Exact versions exposed on the previous
            turn; legacy checkpoints without versions cannot reinforce a rule.
    """
    model_messages = as_model_messages(state.get(STATE_KEY_MESSAGES, []))
    user_memory_enabled = (
        _c.memory_enabled if (_c := runtime_context_if_running()) is not None else True
    )
    user_psyche_enabled = (
        _c.psyche_enabled if (_c := runtime_context_if_running()) is not None else False
    )

    # ===================================================================
    # PHASE 4 - LONG-TERM MEMORY EXTRACTION (Background)
    # ===================================================================
    # Extract psychological profile data from conversation asynchronously.
    # Uses safe_fire_and_forget to prevent GC issues with background tasks.
    # Non-blocking: extraction runs after response is returned to user.
    # Check user memory preference before scheduling extraction
    #
    # GUARD: Skip extraction for automated sources (e.g. scheduled actions).
    # Only direct user-typed messages should feed long-term memory / interests /
    # journal / psyche. The flag travels on the typed run context (ADR-231), set
    # by the caller (scheduled_action_executor passes is_automated_source=True).
    # It used to be read from `configurable` — NOT metadata — because the Langfuse
    # enrichment rebuilds metadata and would drop the key; the context is immune
    # to that rebuild by construction.
    # Proactive notifications (heartbeat, interests) never reach response_node.
    _run_context = runtime_context_if_running()
    _is_automated_source = _run_context is not None and _run_context.is_automated_source
    conversation_id = _run_context.conversation_id if _run_context is not None else None

    try:
        # user_memory_enabled already defined above for injection
        if _is_automated_source:
            _record_extraction(KIND_MEMORY, OUTCOME_AUTOMATED_SOURCE)
            logger.info(
                "memory_extraction_skipped_automated_source",
                run_id=run_id,
            )
        elif not user_memory_enabled:
            _record_extraction(KIND_MEMORY, OUTCOME_USER_DISABLED)
            logger.info(
                "memory_extraction_skipped_user_disabled",
                run_id=run_id,
                user_memory_enabled=user_memory_enabled,
            )
        elif user_msg_is_trivial:
            _record_extraction(KIND_MEMORY, OUTCOME_TRIVIAL)
            safe_fire_and_forget(
                acknowledge_extracted_reply(runtime_user_id_str(None), run_id),
                name="discussion_trivial_reply_receipt",
                run_id=run_id,
                independent_of_graph=True,
            )
            logger.info(
                "memory_extraction_skipped_trivial",
                run_id=run_id,
            )
        else:
            user_id = runtime_user_id_str(None)
            thread_id = config.get("configurable", {}).get("thread_id", "unknown")

            if user_id:
                msg_count = len(state.get(STATE_KEY_MESSAGES, []))
                safe_fire_and_forget(
                    extract_memories_background(
                        user_id=user_id,
                        messages=model_messages,
                        session_id=thread_id,
                        personality_instruction=personality_instruction,
                        conversation_id=conversation_id,
                        parent_run_id=run_id,
                        query_embedding=user_message_embedding,
                        user_timezone=state.get("user_timezone"),
                    ),
                    name=f"memory_extraction_{user_id}_{thread_id[:8]}",
                    run_id=run_id,
                    independent_of_graph=True,
                )
                _record_extraction(KIND_MEMORY, OUTCOME_SCHEDULED)
                logger.info(
                    "memory_extraction_scheduled",
                    run_id=run_id,
                    user_id=user_id,
                    thread_id=thread_id,
                    message_count=msg_count,
                )
            else:
                _record_extraction(KIND_MEMORY, OUTCOME_NO_USER)
                logger.warning(
                    "memory_extraction_skipped_no_user",
                    run_id=run_id,
                    has_configurable="configurable" in config,
                )
    except (ValueError, KeyError, RuntimeError, AttributeError, ImportError, OSError) as e:
        # Graceful degradation - memory extraction failure must not break response_node
        _record_extraction(KIND_MEMORY, OUTCOME_ERROR)
        logger.error(
            "memory_extraction_scheduling_failed",
            run_id=run_id,
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )

    # ===================================================================
    # INTEREST EXTRACTION (Background)
    # ===================================================================
    # Extract user interests from conversation asynchronously.
    # Uses safe_fire_and_forget to prevent GC issues with background tasks.
    # Non-blocking: extraction runs after response is returned to user.
    # GUARD: Same automated source filter as memory extraction above.
    try:
        if _is_automated_source:
            _record_extraction(KIND_INTERESTS, OUTCOME_AUTOMATED_SOURCE)
            logger.info(
                "interest_extraction_skipped_automated_source",
                run_id=run_id,
            )
        elif user_msg_is_trivial:
            _record_extraction(KIND_INTERESTS, OUTCOME_TRIVIAL)
            logger.info(
                "interest_extraction_skipped_trivial",
                run_id=run_id,
            )
        elif not (user_id := runtime_user_id_str(None)):
            _record_extraction(KIND_INTERESTS, OUTCOME_NO_USER)
            logger.debug(
                "interest_extraction_skipped_no_user",
                run_id=run_id,
            )
        else:
            thread_id = config.get("configurable", {}).get("thread_id", "unknown")
            msg_count = len(state.get(STATE_KEY_MESSAGES, []))
            safe_fire_and_forget(
                extract_interests_background(
                    user_id=user_id,
                    messages=model_messages,
                    session_id=thread_id,
                    conversation_id=conversation_id,
                    user_language=user_language,
                    parent_run_id=run_id,  # UPSERT into originating message's token summary
                    user_timezone=state.get("user_timezone"),
                ),
                name=f"interest_extraction_{user_id}_{thread_id[:8]}",
                run_id=run_id,  # Register for awaiting before SSE done
                independent_of_graph=True,
            )
            _record_extraction(KIND_INTERESTS, OUTCOME_SCHEDULED)
            logger.info(
                "interest_extraction_scheduled",
                run_id=run_id,
                user_id=user_id,
                thread_id=thread_id,
                message_count=msg_count,
            )
    except (ValueError, KeyError, RuntimeError, AttributeError, ImportError, OSError) as e:
        # Graceful degradation - interest extraction failure must not break response_node
        _record_extraction(KIND_INTERESTS, OUTCOME_ERROR)
        logger.error(
            "interest_extraction_scheduling_failed",
            run_id=run_id,
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )

    # ===================================================================
    # OPEN LOOP EXTRACTION (Background) — P5, ADR-139
    # ===================================================================
    _schedule_open_loop_extraction(
        config,
        run_id,
        model_messages,
        conversation_id,
        is_automated_source=_is_automated_source,
        user_msg_is_trivial=user_msg_is_trivial,
        user_timezone=state.get("user_timezone"),
    )

    # ===================================================================
    # JOURNAL ENTRY EXTRACTION (Background)
    # ===================================================================
    # Extract journal entries from conversation asynchronously.
    # Uses safe_fire_and_forget to prevent GC issues with background tasks.
    # Non-blocking: extraction runs after response is returned to user.
    # GUARD: Same automated source filter as memory/interest extraction.
    try:
        user_journals_enabled = (
            _c.journals_enabled if (_c := runtime_context_if_running()) is not None else False
        )
        if _is_automated_source:
            _record_extraction(KIND_JOURNAL, OUTCOME_AUTOMATED_SOURCE)
            logger.info(
                "journal_extraction_skipped_automated_source",
                run_id=run_id,
            )
        elif not user_journals_enabled:
            _record_extraction(KIND_JOURNAL, OUTCOME_USER_DISABLED)
            logger.debug(
                "journal_extraction_skipped_user_disabled",
                run_id=run_id,
            )
        elif user_msg_is_trivial:
            _record_extraction(KIND_JOURNAL, OUTCOME_TRIVIAL)
            logger.info(
                "journal_extraction_skipped_trivial",
                run_id=run_id,
            )
        elif not (user_id := runtime_user_id_str(None)):
            _record_extraction(KIND_JOURNAL, OUTCOME_NO_USER)
            logger.debug(
                "journal_extraction_skipped_no_user",
                run_id=run_id,
            )
        else:
            from src.domains.journals.extraction_service import (
                extract_journal_entry_background,
            )

            thread_id = config.get("configurable", {}).get("thread_id", "unknown")
            msg_count = len(state.get(STATE_KEY_MESSAGES, []))
            safe_fire_and_forget(
                extract_journal_entry_background(
                    user_id=user_id,
                    messages=model_messages,
                    session_id=thread_id,
                    personality_instruction=personality_instruction,
                    conversation_id=conversation_id,
                    user_language=user_language,
                    parent_run_id=run_id,
                    assistant_response=final_content,
                    query_embedding=user_message_embedding,
                    previous_turn_injected_ids=previous_journal_injected_ids,
                    previous_turn_injected_revisions=previous_journal_injected_revisions or {},
                    user_timezone=state.get("user_timezone"),
                ),
                name=f"journal_extraction_{user_id}_{thread_id[:8]}",
                run_id=run_id,
                independent_of_graph=True,
            )
            _record_extraction(KIND_JOURNAL, OUTCOME_SCHEDULED)
            logger.info(
                "journal_extraction_scheduled",
                run_id=run_id,
                user_id=user_id,
                thread_id=thread_id,
                message_count=msg_count,
            )
    except (ValueError, KeyError, RuntimeError, AttributeError, ImportError, OSError) as e:
        # Graceful degradation - journal extraction failure must not break response_node
        _record_extraction(KIND_JOURNAL, OUTCOME_ERROR)
        logger.error(
            "journal_extraction_scheduling_failed",
            run_id=run_id,
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )

    # ===================================================================
    # PSYCHE ENGINE: Post-response update (Background)
    # ===================================================================
    # Applies parsed appraisal to psyche state, updates relationship,
    # self-efficacy, and stores summary for SSE done metadata.
    # Non-blocking: runs as fire-and-forget via safe_fire_and_forget.
    try:
        if _is_automated_source:
            _record_extraction(KIND_PSYCHE, OUTCOME_AUTOMATED_SOURCE)
            logger.info(
                "psyche_update_skipped_automated_source",
                run_id=run_id,
            )
        elif not user_psyche_enabled or not settings.psyche_enabled:
            # Still silent in the logs (no log needed for a disabled feature), but
            # now countable: the user preference and the global flag are told apart.
            _record_either(
                KIND_PSYCHE, user_psyche_enabled, OUTCOME_FEATURE_DISABLED, OUTCOME_USER_DISABLED
            )
        elif user_msg_is_trivial:
            _record_extraction(KIND_PSYCHE, OUTCOME_TRIVIAL)
            logger.debug("psyche_update_skipped_trivial", run_id=run_id)
        elif not (user_id := runtime_user_id_str(None)):
            _record_extraction(KIND_PSYCHE, OUTCOME_NO_USER)
            logger.debug("psyche_update_skipped_no_user", run_id=run_id)
        else:
            from src.domains.psyche.post_response import psyche_post_response_background

            safe_fire_and_forget(
                psyche_post_response_background(
                    user_id=user_id,
                    appraisal=psyche_appraisal,
                    run_id=run_id,
                    extraction_revision=runtime_extraction_revision(),
                ),
                name=f"psyche_update_{user_id}_{run_id[:8]}",
                run_id=run_id,
                independent_of_graph=True,
            )
            _record_extraction(KIND_PSYCHE, OUTCOME_SCHEDULED)
            logger.info(
                "psyche_update_scheduled",
                run_id=run_id,
                user_id=user_id,
                has_appraisal=psyche_appraisal is not None,
            )
            _schedule_appraisal_observation(state, user_id, run_id, final_content, psyche_appraisal)
    except Exception as e:
        _record_extraction(KIND_PSYCHE, OUTCOME_ERROR)
        logger.error(
            "psyche_update_scheduling_failed",
            run_id=run_id,
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )

    # ===================================================================
    # RECURRENCE LEDGER (Background) — P12, ADR-140
    # ===================================================================
    # Deterministic, no LLM: append one occurrence of the request shape (the
    # primary domain — the local date and hour are DATA, never part of the
    # key) so the initiative suggestion can detect "same ask, same moment,
    # day after day".
    try:
        from src.domains.agents.analysis.query_intelligence_helpers import (
            resolve_actionable_domain,
        )

        qi_primary = resolve_actionable_domain(state)
        if _is_automated_source or user_msg_is_trivial:
            # same exclusions as the sibling extractions
            _record_either(
                KIND_RECURRENCE,
                _is_automated_source,
                OUTCOME_AUTOMATED_SOURCE,
                OUTCOME_TRIVIAL,
            )
        elif not settings.habits_enabled:
            # The ledger is habit LEARNING (ADR-214), gated by the habits
            # capability — never by the chat card's own flag
            # (RECURRENCE_SUGGESTION_ENABLED only decides whether a habit
            # proposal may appear under an answer, ADR-375). The deployment ceiling is read
            # here, synchronously; the operator switch and the person's own
            # switch are read in the background task.
            _record_extraction(KIND_RECURRENCE, OUTCOME_FEATURE_DISABLED)  # no ledger writes
        elif not qi_primary:
            # only actionable domain queries can recur into automations
            _record_extraction(KIND_RECURRENCE, OUTCOME_NOT_APPLICABLE)
        elif not (user_id := runtime_user_id_str(None)):
            # No runtime identity: nothing can be attributed. Counted rather
            # than dropped — this branch used to end the chain in silence.
            _record_extraction(KIND_RECURRENCE, OUTCOME_NO_USER)
        else:
            from zoneinfo import ZoneInfo

            from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
            from src.domains.agents.services.recurrence_ledger import (
                build_signature,
                record_occurrence_if_allowed,
            )

            try:
                user_tz = ZoneInfo(state.get("user_timezone", DEFAULT_USER_DISPLAY_TIMEZONE))
            except KeyError, ValueError, TypeError:
                user_tz = ZoneInfo(DEFAULT_USER_DISPLAY_TIMEZONE)
            from datetime import datetime

            # The signature is the domain only — the local date and hour are
            # recorded as DATA for the recurring needs (ADR-375: the hour
            # describes a need, it never conditions it), and so is the
            # analyzer's intent (Q4, 2026-09-11): « what the person usually
            # asks for » travels inside the payload, never inside the key.
            now_local = datetime.now(user_tz)
            signature = build_signature(qi_primary)
            usual_intent = _analyzer_intent(state)
            # The person's own switch is read INSIDE the background task
            # (``record_occurrence_if_allowed``): the turn pays nothing, and a
            # refusal is counted on the write counter as ``user_disabled``.
            track_graph_writer(
                safe_fire_and_forget(
                    record_occurrence_if_allowed(
                        user_id,
                        signature,
                        local_date=now_local.date(),
                        local_hour=now_local.hour + now_local.minute / 60.0,
                        settings=settings,
                        intent=usual_intent,
                    ),
                    name=f"recurrence_record_{user_id}",
                    run_id=run_id,
                )
            )
            _record_extraction(KIND_RECURRENCE, OUTCOME_SCHEDULED)
    except Exception as e:
        # Graceful degradation — the ledger is advisory, but a scheduling
        # failure is a defect on the turn's own path (like its siblings
        # above), not a Redis hiccup: logged at error so production sees it.
        _record_extraction(KIND_RECURRENCE, OUTCOME_ERROR)
        logger.error(
            "recurrence_record_scheduling_failed",
            run_id=run_id,
            error_type=type(e).__name__,
            exc_info=True,
        )
