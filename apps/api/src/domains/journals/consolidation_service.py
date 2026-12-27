"""
Periodic journal consolidation service.

Runs as an APScheduler background task to review and maintain journal entries.
The assistant autonomously manages its own journals: deepening reflections,
merging similar entries, summarizing verbose ones, and cleaning up obsolete notes.

Key design decisions:
- Loads ALL active entries for full review (unlike extraction which is targeted)
- Reads the last days of the exchange history as one block, unless the person
  switched that reading off (ADR-416 amendment 2026-12-10)
- Notes what that block shows of the person as observations citing their lines, at
  least one said since the last consolidation; a rule is never created from nowhere
  (cold review, ADR-079 amendment 2026-12-22)
- Size enforcement: if over limit, the prompt instructs cleanup
- Uses JournalService for CRUD (char_count + embedding consistency)
- Token tracking via TrackingContext (real costs)
- ONE run per consolidation: the model call, every embedding its actions write,
  and its row in the decision register — LIA's own initiative, filed once the
  model answered (ADR-263 amendment 2026-09-27; before, 84 consolidations in twelve days
  billed their call and their embeddings under two runs each and reached the
  register not once)
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, tzinfo
from functools import lru_cache
from time import time
from typing import Any, Final
from uuid import UUID, uuid4

from src.core.config import settings
from src.core.constants import JOURNAL_CONSOLIDATION_WITH_HISTORY_DEFAULT
from src.core.i18n import get_language_name, normalize_language
from src.core.llm_config_helper import (
    get_effective_context_window_for_slot,
    get_llm_config_for_agent,
)
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.time_utils import resolve_user_timezone
from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource
from src.domains.health_metrics.prompt_context import opted_in_health_context
from src.domains.journals.cold_review import ReviewWindow
from src.domains.journals.consolidation_controls import (
    ConsolidationCompletionUnknown,
    ConsolidationControlRefused,
)
from src.domains.journals.consolidation_entries import format_all_entries as _format_all_entries
from src.domains.journals.consolidation_lifecycle import (
    ConsolidationAttempt,
    ConsolidationSnapshot,
    claim_consolidation,
    consolidation_bound_seconds,
    current_snapshot,
    finish_attempt,
)
from src.domains.journals.consolidation_output import (
    MaintenanceOutput,
)
from src.domains.journals.consolidation_output import (
    parse_maintenance_output as _parse_consolidation_result,
)
from src.domains.journals.consolidation_settlement import settle_maintenance
from src.domains.journals.constants import JOURNAL_ENTRY_CONTENT_MAX_LENGTH
from src.domains.journals.conversation_sources import HistoryBlock
from src.domains.journals.conversation_sources import (
    build_usage_patterns_section as _build_usage_patterns_section,
)
from src.domains.journals.conversation_sources import (
    load_conversation_history as _load_conversation_history,
)
from src.domains.journals.conversation_sources import (
    render_usage_patterns_section as render_usage_patterns_section,
)
from src.domains.journals.evidence import certified_confirmations
from src.domains.journals.extraction_service import (
    _persist_journal_tokens,
    _update_user_last_cost,
)
from src.domains.journals.maintenance_actions import admit_maintenance, repair_maintenance
from src.domains.journals.portrait_diagnostics import (
    log_consolidation_failure,
    log_consolidation_rejection,
)
from src.domains.journals.portrait_sources import build_portrait_source_sections
from src.domains.journals.prompt_builders import build_consolidation_prompt
from src.domains.journals.prompt_builders import consolidation_lines as _consolidation_lines
from src.infrastructure.llm.answer_text import NoFinishedAnswer, required_answer
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.invoke_helpers import invoke_with_instrumentation
from src.infrastructure.llm.message_view import present_label
from src.infrastructure.llm.token_capture import TokenCaptureHandler
from src.infrastructure.llm.usage_metadata import model_name_of, model_name_of_response
from src.infrastructure.observability.debug_model import ObservedModel
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.owner_identity_reader import load_owner_identity
from src.infrastructure.proactive.tracking import settle_known_billing

logger = get_logger(__name__)

#: The route a consolidation reads as in the decision register.
CONSOLIDATION_ROUTE: Final[str] = "journal_consolidation"


@lru_cache(maxsize=1)
def _scaffold_lines() -> dict[str, str]:
    """The INPUT sections' scaffolds (headers, lines, directives), read once."""
    return dict(parse_prompt_sections(read_prompt_file("journal_portrait_source_lines"), 2))


def render_health_signals_section(block: str) -> str:
    """The health block around what the health service produced (pure).

    Args:
        block: The health context lines.

    Returns:
        The section text.
    """
    lines = _scaffold_lines()
    return "\n".join([lines["health_header"], block, lines["health_directive"]])


def size_directives(usage_pct: float) -> tuple[str, str]:
    """The size warning and the management instruction for a measured usage.

    Args:
        usage_pct: Journal size as a percentage of the limit.

    Returns:
        ``(warning, instruction)`` — the warning is empty under 80 %.
    """
    lines = _consolidation_lines()
    if usage_pct > 100:
        return lines["size_exceeded"], lines["size_reduce"]
    if usage_pct > 80:
        return lines["size_approaching"], lines["size_reduce"]
    return "", lines["size_within"]


async def _maybe_build_health_signals_section(user_id: UUID) -> str:
    """Return the opted-in Health Metrics block for the consolidation prompt.

    The gate is the one door's (``health_metrics.prompt_context``); this
    surface only frames the block. The ``{health_signals_section}``
    placeholder is optional, so nothing is framed when there is nothing.

    Args:
        user_id: Owner user UUID.

    Returns:
        A "## HEALTH SIGNALS" section or an empty string.
    """
    block = await opted_in_health_context(user_id, surface="journal_consolidation")
    return render_health_signals_section(block) if block else ""


def _size_directives_for(total_chars: int, max_total_chars: int) -> tuple[str, str]:
    usage_pct = (total_chars / max_total_chars * 100) if max_total_chars > 0 else 0
    return size_directives(usage_pct)


async def _conversation_section(
    user_id: UUID,
    *,
    enabled: bool,
    zone: tzinfo,
    window_tokens: int,
    until: datetime,
    review: ReviewWindow | None,
) -> HistoryBlock:
    """The last days of the exchange history, under its share of the slot's window.

    Args:
        user_id: The account.
        enabled: The person's own choice to let the consolidation read their exchanges.
        zone: The person's display zone, in which each line is dated.
        window_tokens: The consolidation slot's effective context window.
        until: The instant this pass reads at: the block ends there.
        review: What this pass reviews, or None when it notes nothing.

    Returns:
        The block and the references a recurrence or an observation may cite; an empty
        block when the person switched it off or nothing was said.
    """
    if not enabled:
        return HistoryBlock()
    return await _load_conversation_history(
        user_id,
        zone=zone,
        max_days=settings.journal_consolidation_history_max_days,
        max_exchanges=settings.journal_consolidation_history_max_exchanges,
        budget_tokens=int(window_tokens * settings.journal_consolidation_history_window_fraction),
        until=until,
        review=review,
    )


def _review_window(reviewed_until: datetime | None) -> ReviewWindow | None:
    """What a pass reviews of what was said: the lines since the last one it settled.

    Args:
        reviewed_until: When the account was last consolidated, or None.

    Returns:
        The window, or None when the cold review is switched off.
    """
    if settings.journal_consolidation_observations_max <= 0:
        return None
    return ReviewWindow(reviewed_until)


def _notes_to_ask(history: HistoryBlock) -> int:
    """How many notes the prompt asks for: none when the block shows no line to review.

    The admission keeps its own bound (the setting): the prompt only promises the
    review when there is something to review (ADR-284).

    Args:
        history: The block this pass reads.

    Returns:
        The published number of notes, or zero.
    """
    return settings.journal_consolidation_observations_max if history.shows_new else 0


def _sources_unavailable(provenance: dict[str, Any]) -> bool:
    return any(
        source.get("status") == "unavailable" and source.get("reason") != "over_budget"
        for source in provenance.get("sources", {}).values()
    )


def _validated_model_output(result: Any) -> MaintenanceOutput:
    """What a finished answer asks of the journal; any other is refused, and says why."""
    try:
        return _parse_consolidation_result(required_answer(result))
    except NoFinishedAnswer as unfinished:
        return MaintenanceOutput(error=str(unfinished))


async def _finish_consolidation_attempt(
    user_id: UUID,
    snapshot: ConsolidationSnapshot | None,
    status: str,
    attempt: ConsolidationAttempt | None,
) -> None:
    if snapshot is None:
        return
    if attempt is not None:
        attempt.status = status
    await finish_attempt(user_id, snapshot, status)


async def _current_personality_code(db: Any, user: Any) -> str | None:
    """Resolve the personality captured by the current account preferences."""
    from src.domains.personalities.service import PersonalityService

    personality_id = getattr(user, "personality_id", None)
    if personality_id is None:
        return None
    personality = await PersonalityService(db).get_by_id(personality_id)
    return personality.code if personality else None


async def _run_consolidation(
    user_id: UUID,
    personality_instruction: str | None,
    personality_code: str | None,
    user_language: str,
    consolidation_with_history: bool = JOURNAL_CONSOLIDATION_WITH_HISTORY_DEFAULT,
    max_total_chars: int = 40000,
    max_entry_chars: int = JOURNAL_ENTRY_CONTENT_MAX_LENGTH,
    *,
    manual: bool = False,
    attempt: ConsolidationAttempt | None = None,
) -> int:
    """
    Run journal consolidation for a single user.

    The LLM reviews all active entries and decides what maintenance is needed:
    deepen, merge, create, summarize, or delete entries.

    Args:
        user_id: User UUID
        personality_instruction: Active personality prompt text
        personality_code: Active personality code (e.g., "cynic")
        user_language: User's configured language
        consolidation_with_history: Whether the last days of the exchange history are read
        max_total_chars: User's configured max total characters
        max_entry_chars: User's configured max characters per entry (prompt constraint)

    Returns:
        Number of actions applied
    """
    from src.infrastructure.database import get_db_context

    run_id = f"journal_consolidation_{uuid4().hex}"
    started_at = datetime.now(UTC)
    model_answered = False
    failed = False
    snapshot = None
    status = "failed"
    result = None
    capture = None
    model_name = ""
    llm_started_at = 0.0
    try:
        snapshot = await claim_consolidation(user_id, uuid4(), manual=manual, attempt=attempt)
        if snapshot is None:
            return 0
        # Load all active entries
        async with get_db_context() as db:
            from src.domains.journals.service import JournalService

            user = await current_snapshot(db, user_id, snapshot, manual=manual)
            if user is None:
                status = "stale"
                return 0
            # Caller preferences may already be stale when the lease is taken.
            user_language = normalize_language(getattr(user, "language", user_language))
            consolidation_with_history = bool(
                getattr(user, "journal_consolidation_with_history", consolidation_with_history)
            )
            max_total_chars = getattr(user, "journal_max_total_chars", max_total_chars)
            max_entry_chars = getattr(user, "journal_max_entry_chars", max_entry_chars)
            # The last settled pass's read instant: what was said since is new to this one.
            review = _review_window(getattr(user, "journal_last_consolidated_at", None))
            zone = resolve_user_timezone(user)
            personality_code = await _current_personality_code(db, user)
            service = JournalService(db)
            entries = await service.get_all_active(user_id)
            # What the promotion of an observation rests on: its recorded confirmations.
            certified = await certified_confirmations(db, entries)
            total_chars = await service.repo.get_total_chars(user_id)

        # Format entries for prompt
        all_entries_text = _format_all_entries(entries)

        # Size warning
        size_warning, size_management_instruction = _size_directives_for(
            total_chars, max_total_chars
        )

        # Observed usage patterns (factual, lightweight — no LLM, no PII reproduction)
        usage_patterns_section = await _build_usage_patterns_section(user_id)

        # The last days of the exchange history, read as one block under its own
        # share of the slot's window (ADR-416 amendment 2026-12-10), up to the instant
        # this pass settles as read: a line said meanwhile is new to the next pass.
        context_window = get_effective_context_window_for_slot("journal_consolidation")
        history = await _conversation_section(
            user_id,
            enabled=consolidation_with_history,
            zone=zone,
            window_tokens=context_window,
            until=snapshot.captured_at,
            review=review,
        )

        # Health Metrics signals — empty string when disabled / no data.
        health_signals_section = await _maybe_build_health_signals_section(user_id)

        # The portrait sources (part B, nine since 2026-10-12), each under its own
        # gates, whole, under one share of the slot's window, with the provenance
        # the portrait will be persisted with.
        sources = await build_portrait_source_sections(
            user_id,
            user_language,
            journal_entries=len(entries),
            window_tokens=context_window,
        )
        if _sources_unavailable(sources.provenance):
            failed = True
            status = "sources_unavailable"
            return 0

        # Build prompt (shared renderer — see domains/journals/prompt_builders.py)
        prompt = build_consolidation_prompt(
            all_entries=all_entries_text,
            current_chars=total_chars,
            max_chars=max_total_chars,
            size_warning=size_warning,
            # On the clock the exchange below is stamped with (ADR-381).
            current_datetime=present_label(zone),
            conversation_history_section=history.text,
            usage_patterns_section=usage_patterns_section,
            # The model reads the language's NAME, never a code (ADR-284).
            language_name=get_language_name(user_language),
            max_entry_chars=max_entry_chars,
            size_management_instruction=size_management_instruction,
            health_signals_section=health_signals_section,
            personality_code=personality_code,
            portrait_sources=sources.sections,
            identity=await load_owner_identity(user_id),
            # The step is in the prompt only when the block shows a line to review.
            cold_review_observations_max=_notes_to_ask(history),
        )

        # Recheck the same consent/source snapshot immediately before paying.
        async with get_db_context() as db:
            if await current_snapshot(db, user_id, snapshot, manual=manual) is None:
                status = "stale"
                return 0
        # Call LLM
        requested_model = get_llm_config_for_agent(settings, "journal_consolidation").model
        llm = get_llm("journal_consolidation")
        observed_model = ObservedModel.from_client(llm)
        configured_model = model_name_of(llm) or requested_model
        llm_started_at = time()
        from src.infrastructure.cache.pricing_cache import capture_pricing_snapshot

        pricing_snapshot = capture_pricing_snapshot()
        capture = TokenCaptureHandler(configured_model)
        known_calls_before = len(capture.get_billing_records(configured_model))
        try:
            result = await invoke_with_instrumentation(
                llm=llm,
                llm_type="journal_consolidation",
                messages=prompt,
                user_id=str(user_id),
                config={"callbacks": [capture]},
            )
            # Billing may fail next; the received answer still owns a journal act.
            model_answered = True
        finally:
            model_name = model_name_of_response(result) or configured_model
            if result is not None:
                capture.ensure_response_record(
                    result,
                    model_name=model_name,
                    started_at=llm_started_at,
                    snapshot=pricing_snapshot,
                    known_calls_before=known_calls_before,
                )
            await settle_known_billing(
                _persist_journal_tokens(
                    user_id=str(user_id),
                    session_id="consolidation",
                    conversation_id=None,
                    result=result,
                    model_name=model_name,
                    parent_run_id=run_id,
                    node_name="journal_consolidation",
                    duration_ms=(time() - llm_started_at) * 1000,
                    started_at=llm_started_at,
                    requested_model=requested_model,
                    capture=capture,
                    observed_model=observed_model,
                    failed=result is None,
                )
            )
        parsed = _validated_model_output(result)
        if not parsed.valid:
            failed = True
            status = "invalid_output"
            logger.warning(
                "journal_consolidation_invalid_output", user_id=str(user_id), reason=parsed.error
            )
            return 0
        # An abstraction its supports cannot carry is filed at the level they carry, an
        # observation its evidence does not carry stays one in level and in words, a
        # recurrence keeps the lines said after its rule, and an action the snapshot
        # refuses is dropped alone: none voids the paid batch (measured 2026-10-12 c and
        # 2026-10-13, ADR-343; ADR-079 amendment 2026-12-22 b).
        parsed = repair_maintenance(parsed, entries, certified=certified, cited=history.refs)
        # A recurrence and an observation cite the references of THIS pass's history
        # block (J7, cold review); a pass notes no more than the published number.
        parsed = admit_maintenance(
            parsed,
            entries,
            max_entry_chars,
            cited=history.refs,
            observations_max=settings.journal_consolidation_observations_max,
            certified=certified,
        )
        from src.infrastructure.llm.embedding_context import (
            get_embedding_context,
            restore_embedding_context,
            set_embedding_context,
        )

        previous_embedding_context = get_embedding_context()
        set_embedding_context(
            user_id=str(user_id), session_id="journal_consolidation", run_id=run_id
        )
        try:
            applied_count, status = await settle_maintenance(
                user_id,
                snapshot,
                parsed,
                entries,
                sources,
                manual=manual,
                personality_code=personality_code,
                max_entry_chars=max_entry_chars,
                cited=history.refs,
                certified=certified,
            )
        finally:
            restore_embedding_context(previous_embedding_context)
        failed = status not in ("success", "no_op")
        logger.info(
            "journal_consolidation_completed",
            user_id=str(user_id),
            actions_applied=applied_count,
            status=status,
        )
        return applied_count

    except ConsolidationControlRefused, ConsolidationCompletionUnknown:
        failed = True
        status = "failed"
        raise
    except ValueError as e:
        failed = True
        status = "invalid_output"
        log_consolidation_rejection(logger, user_id, e)
        return 0
    except Exception as e:
        failed = True
        status = "failed"
        log_consolidation_failure(logger, user_id, e)
        return 0
    except asyncio.CancelledError:
        failed = True
        status = "failed"
        raise
    finally:
        known_spend = capture is not None and bool(capture.get_billing_records(model_name))
        if capture is not None and (result is not None or known_spend):
            # Both sequential phases belong to this run and to its cost display.
            await _update_user_last_cost(
                str(user_id),
                result,
                model_name,
                source="consolidation",
                started_at=llm_started_at,
                capture=capture,
            )
        await _finish_consolidation_attempt(user_id, snapshot, status, attempt)
        # No answer, no known spend: no turn (the register's own rule).
        if model_answered or known_spend:
            await _file_consolidation(user_id, run_id, started_at, failed=failed)


async def consolidate_journals_for_user(
    user_id: UUID,
    personality_instruction: str | None,
    personality_code: str | None,
    user_language: str,
    consolidation_with_history: bool = JOURNAL_CONSOLIDATION_WITH_HISTORY_DEFAULT,
    max_total_chars: int = 40000,
    max_entry_chars: int = JOURNAL_ENTRY_CONTENT_MAX_LENGTH,
    *,
    manual: bool = False,
    attempt: ConsolidationAttempt | None = None,
) -> int:
    """Run bounded maintenance behind the same account lease for every caller."""
    try:
        async with asyncio.timeout(consolidation_bound_seconds()):
            return await _run_consolidation(
                user_id,
                personality_instruction,
                personality_code,
                user_language,
                consolidation_with_history,
                max_total_chars,
                max_entry_chars,
                manual=manual,
                attempt=attempt,
            )
    except TimeoutError:
        logger.warning("journal_consolidation_timeout", user_id=str(user_id))
        return 0


async def _file_consolidation(
    user_id: UUID, run_id: str, started_at: datetime, *, failed: bool
) -> None:
    """File one consolidation in the decision register, as LIA's own act. Never raises.

    Args:
        user_id: Whose journal was consolidated.
        run_id: The run its model call and its embeddings were billed under.
        started_at: When the consolidation began.
        failed: Whether it broke after the model answered.
    """
    decision = out_of_turn_decision(
        run_id=run_id, user_id=user_id, thread_id=run_id, source=EffectSource.PROACTIVE.value
    )
    decision.route = CONSOLIDATION_ROUTE
    decision.started_at = started_at
    decision.outcome = DecisionOutcome.FAILED if failed else DecisionOutcome.ANSWERED
    await record_decision_once(decision)
