"""
Heartbeat Proactive Task implementation.

Implements the ProactiveTask Protocol for heartbeat autonome notifications.
Key design: the LLM decision is in select_target() (not generate_content()),
so that a "skip" correctly maps to "no_target" in the runner (not "content_failed").

Two-phase LLM approach:
1. select_target(): Context aggregation + LLM decision (structured output)
2. generate_content(): Message rewrite with user personality + language
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import UUID, uuid4

import structlog

from src.core.config import get_settings
from src.core.constants import (
    HEARTBEAT_ENRICHMENT_CONTEXT_ID,
    HEARTBEAT_NOTIFY_END_HOUR_DEFAULT,
    HEARTBEAT_NOTIFY_START_HOUR_DEFAULT,
)
from src.core.i18n import normalize_language
from src.core.llm_usage import LLMBillingRecord
from src.core.time_utils import resolve_user_timezone
from src.domains.habits.presence import last_seen_at
from src.domains.habits.tick_scoring import TickSurface, should_defer_tick_for_rhythm
from src.domains.heartbeat import work as heartbeat_work
from src.domains.heartbeat.context_aggregator import ContextAggregator
from src.domains.heartbeat.cooldown_bumps import bump_used_open_loops, bump_used_workboard
from src.domains.heartbeat.delivery import delivery_traits, nature_of, title_of
from src.domains.heartbeat.departure import departure_due, note_departure_told
from src.domains.heartbeat.engagement import note_replyable
from src.domains.heartbeat.models import HeartbeatTrigger
from src.domains.heartbeat.opening import conversation_for
from src.domains.heartbeat.prompts import (
    generate_heartbeat_message,
    get_heartbeat_decision,
)
from src.domains.heartbeat.schemas import HeartbeatContext, HeartbeatOutcome, HeartbeatTarget
from src.domains.heartbeat.sms_context import settle_sms_notification
from src.domains.heartbeat.worked_memory import recent_worked
from src.domains.moments.busy_gate import agenda_verdict
from src.domains.moments.schemas import ServedMoment
from src.domains.push_channels.wake import WakePayload
from src.infrastructure.database import get_db_context
from src.infrastructure.observability.metrics_habits import (
    heartbeat_ticks_deferred_total,
)
from src.infrastructure.observability.metrics_heartbeat import heartbeat_decisions_total
from src.infrastructure.observability.metrics_registry import heartbeat_enrichment_total
from src.infrastructure.observability.series_at_zero import export_at_zero
from src.infrastructure.proactive.admission import (
    ExemptsActivityCooldown,
    admitted_past_activity,
)
from src.infrastructure.proactive.base import (
    ContentSource,
    ProactiveSelectionError,
    ProactiveTaskResult,
)

logger = structlog.get_logger(__name__)


def _export_decision_series() -> None:
    """Expose every trigger × outcome series from the start, at zero (run at import).

    ``increase()`` cannot see the increment that creates a series: a decision
    that failed once would read 0 on the panel made to show it.
    """
    export_at_zero(
        heartbeat_decisions_total,
        trigger=get_args(HeartbeatTrigger),
        outcome=(outcome.value for outcome in HeartbeatOutcome),
    )


_export_decision_series()


@dataclass(frozen=True, slots=True)
class _Writing:
    """What writing the message here added to a target: its spend, and the facts it cites."""

    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cache: int = 0
    tokens_cache_write: int = 0
    billing_records: tuple[LLMBillingRecord, ...] = ()
    citations: tuple[str, ...] = ()
    story_keys: tuple[str, ...] = ()


def _as_uuid(value: str | None) -> UUID | None:
    """Read a notification identifier, or admit it is not one.

    ``generate_content`` always produces a UUID, so the ``None`` return is
    reserved for results built elsewhere — older callers and test fakes. It is
    a real degradation, not a detail: the row then gets a generated id that no
    archived card points at, so its feedback buttons would resolve to nothing.
    Hence the warning rather than a silent fallback.

    Args:
        value: The result's ``target_id``.

    Returns:
        The parsed UUID, or ``None`` when the value cannot be one.
    """
    if value is None:
        return None
    try:
        return UUID(value)
    except ValueError:
        logger.warning(
            "heartbeat_target_id_not_a_uuid",
            reason="audit row will not be reachable from its archived card",
        )
        return None


class HeartbeatProactiveTask(ExemptsActivityCooldown):
    """Proactive task for heartbeat autonome notifications.

    Implements the ProactiveTask protocol to:
    1. Aggregate context from multiple sources (calendar, weather, interests, etc.)
    2. Let LLM decide if notification is warranted (structured output)
    3. Generate personalized message with user's personality and language
    4. Record audit trail and store conversational context

    Declares the one exemption from the activity cooldown: a departure advice
    due now passes while the person writes to LIA, and only it
    (``exempts_from_activity_cooldown``).
    """

    task_type: str = "heartbeat"

    #: How this sweep names its window and period for the learned-rhythm
    #: deferral — the same fields and fallbacks as its eligibility checker
    #: (pinned by ``test_habit_tick_scoring``).
    tick_surface: TickSurface = TickSurface(
        task_type="heartbeat",
        start_hour_field="heartbeat_notify_start_hour",
        end_hour_field="heartbeat_notify_end_hour",
        default_start_hour=HEARTBEAT_NOTIFY_START_HOUR_DEFAULT,
        default_end_hour=HEARTBEAT_NOTIFY_END_HOUR_DEFAULT,
        interval_setting="heartbeat_notification_interval_minutes",
    )

    def __init__(
        self,
        wake: WakePayload | None = None,
        moment: ServedMoment | None = None,
    ) -> None:
        """Args:
        wake: The push wake being served (ADR-261), or None for a tick.
        moment: The anticipated moment being served (ADR-281), or None. Never
            both: a wake answers « something changed », a moment answers « this
            instant arrived », and one decision cannot be taken for two reasons.
        """
        self.wake = wake
        self.moment = moment

    async def exempts_from_activity_cooldown(self, user: Any) -> bool:
        """Whether a departure advice is due now: it alone passes the cooldown.

        A tick only. A wake or a moment carries a reason of its own, and a
        departure due meanwhile is carried by the next tick: the advice's window
        is one global cooldown and one pass wide (``departure``).

        Args:
            user: The account row the pass is for.

        Returns:
            True when this tick may tell a departure advice the person is due.
        """
        if self.wake is not None or self.moment is not None:
            return False
        return await departure_due(user.id, user, get_settings())

    async def check_eligibility(
        self,
        user_id: UUID,
        user_settings: dict[str, Any],
        now: datetime,
    ) -> bool:
        """Check task-specific eligibility.

        Common checks (time window, cooldowns, activity) are handled by
        EligibilityChecker. This checks heartbeat-specific conditions, then
        the deterministic tick scoring (ADR-214 §11.2, own flag, default
        OFF): a tick outside the learned rhythm defers ONLY when a later
        same-day tick can land inside a learned window within the user's
        bounds — anti-starvation is the rule's core, and every failure path
        fails open to the current behavior.
        """
        if not user_settings.get("heartbeat_enabled", False):
            return False
        # ONE calendar read (cached), two questions. Before the rhythm, and
        # before any model call: someone in a meeting is the one person the
        # activity cooldown reads as MOST available, because they are
        # precisely not typing.
        verdict = await agenda_verdict(user_id, now, surface=self.task_type)
        if verdict is not None and verdict.busy:
            heartbeat_ticks_deferred_total.labels(
                task_type=self.task_type, day_class="unknown", reason="in_meeting"
            ).inc()
            return False
        if self.wake is not None or self.moment is not None:
            # An event and an instant are answered when they happen (ADR-261,
            # ADR-281): the learned rhythm defers a tick to a window hours
            # away, never a wake — consumed when served, « later today » means
            # « lost » — nor a moment, whose own window is short. Both stood
            # aside for a meeting in progress just above: the next tick reads
            # the mail from the anchor the refused wake did not advance, and
            # the sweep hands a refused moment back to be asked again (ADR-281
            # amendment 2026-12-08).
            return True
        if await should_defer_tick_for_rhythm(
            user_id,
            user_settings,
            get_settings(),
            surface=self.tick_surface,
            imminent_event_at=verdict.next_start if verdict is not None else None,
        ):
            return False
        return True

    async def select_target(
        self,
        user_id: UUID,
    ) -> HeartbeatTarget | None:
        """Aggregate the context and take the decision.

        Every way out is counted once (``heartbeat_decisions_total``), under
        what woke the decision.

        Returns:
            The target when the decision is to notify, None when it is a
            silence — the runner then records « no target ».

        Raises:
            ProactiveSelectionError: The decision could not be taken — a source
                broke the aggregation, the model did not answer. It used to be
                returned as a silence, which the moment sweep filed as the model
                declining and which consumed the moment (ADR-303).
        """
        try:
            return await self._decide(user_id)
        except Exception as e:
            logger.error(
                "heartbeat_select_target_failed",
                user_id=str(user_id),
                error=str(e),
                error_type=type(e).__name__,
            )
            self._count(HeartbeatOutcome.FAILED)
            raise ProactiveSelectionError("heartbeat decision") from e

    def _count(self, outcome: HeartbeatOutcome) -> None:
        """File one way out of a decision under what woke it."""
        heartbeat_decisions_total.labels(trigger=self._trigger(), outcome=outcome.value).inc()

    async def _context_for(self, user_id: UUID) -> tuple[Any, HeartbeatContext] | None:
        """The account and what a decision can rest on.

        Args:
            user_id: The account the decision is for.

        Returns:
            The account row and its aggregated context, or None when there is no
            decision to take: the account is gone, has been away too long, or
            nothing was aggregated that a decision could rest on.
        """
        settings = get_settings()

        async with get_db_context() as db:
            from src.domains.users.models import User

            user = await db.get(User, user_id)
            if not user:
                # Gone between the runner's selection and here: nothing was decided.
                return None

            # Early-exit: skip if user inactive for too long (save tokens)
            inactive_days = getattr(settings, "heartbeat_inactive_skip_days", 7)
            # ADR-214 amendment: a user who READS without logging in again
            # is not inactive (last_login alone silenced two accounts).
            last_seen = await last_seen_at(user)
            if last_seen is not None:
                days_since = (datetime.now(UTC) - last_seen).days
                if days_since > inactive_days:
                    logger.debug(
                        "heartbeat_skip_inactive_user",
                        user_id=str(user_id),
                        days_inactive=days_since,
                    )
                    self._count(HeartbeatOutcome.INACTIVE)
                    return None

            # Aggregate context from all sources in parallel
            aggregator = ContextAggregator(db, wake=self.wake)
            context = await aggregator.aggregate(user_id, user)
            if self.wake is not None:
                context.wake_trigger = self.wake.provider
            if self.moment is not None:
                context.moment = self.moment
            # Admitted while the person writes: the departure advice alone.
            context.departure_only = admitted_past_activity()

        if heartbeat_work.work_enabled():
            # What a work found nothing worth telling about lately: never worked again.
            context.recent_worked = await recent_worked(
                user_id, zone=resolve_user_timezone(user), now=datetime.now(UTC)
            )

        if not context.has_meaningful_context():
            logger.debug(
                "heartbeat_skip_no_context",
                user_id=str(user_id),
                failed_sources=context.failed_sources,
            )
            self._count(HeartbeatOutcome.NO_CONTEXT)
            return None
        return user, context

    async def _decide(self, user_id: UUID) -> HeartbeatTarget | None:
        """Take the decision and count what became of it.

        Args:
            user_id: The account the decision is for.

        Returns:
            The target when the decision is to notify, else None.
        """
        prepared = await self._context_for(user_id)
        if prepared is None:
            return None
        user, context = prepared

        # LLM Decision (structured output, cheap model)
        user_language = normalize_language(getattr(user, "language", None))
        work = heartbeat_work.work_enabled()
        decision, tok_in, tok_out, tok_cache, tok_write, records = await get_heartbeat_decision(
            context, user_language=user_language, user_id=user_id, work=work
        )

        # Fail-open guard (ADR-135): interest_topic must be one of the
        # injected sample topics — anything else is dropped, never trusted.
        if decision.interest_topic is not None:
            sample_topics = {i.get("topic") for i in (context.trending_interests or [])}
            if decision.interest_topic not in sample_topics:
                # A secondary field the guard tolerates: the topic is dropped, the
                # decision kept (a closed list in the schema would refuse the whole
                # decision for one stray word). Said at INFO: nothing for an operator.
                logger.info(
                    "heartbeat_interest_topic_invalid",
                    user_id=str(user_id),
                    invalid_topic_length=len(decision.interest_topic),
                )
                decision.interest_topic = None

        if decision.action == "skip":
            self._count(decision.outcome)
            logger.info(
                "heartbeat_llm_skip",
                user_id=str(user_id),
                outcome=decision.outcome.value,
                reason_length=len(decision.reason),
                tokens_in=tok_in,
                tokens_out=tok_out,
            )
            # Track decision tokens even for skips — they cost money and must
            # appear in the dashboard/user statistics. Without this, skip tokens
            # are silently lost since the runner only calls track_proactive_tokens()
            # on successful dispatches.
            await self._track_skip_tokens(user_id, tok_in, tok_out, tok_cache, tok_write, records)
            return None

        target = HeartbeatTarget(
            context=context,
            decision=decision,
            decision_tokens_in=tok_in,
            decision_tokens_out=tok_out,
            decision_tokens_cache=tok_cache,
            decision_tokens_cache_write=tok_write,
            billing_records=records,
        )
        if not work or not heartbeat_work.work_wanted(target):
            self._count(decision.outcome)
            return target
        return await self._worked(user_id, target, user_language)

    async def _worked(
        self, user_id: UUID, target: HeartbeatTarget, user_language: str
    ) -> HeartbeatTarget | None:
        """Work the retained subject before it is told, and count what became of it once.

        Args:
            user_id: The account the decision is for.
            target: The decision that notifies.
            user_language: The person's language.

        Returns:
            What is told — the worked message, or the fact to write in one call — or None
            when the work found nothing worth telling (its spend billed with the decision's).
        """
        settled = await heartbeat_work.work_on(
            user_id,
            target,
            language=user_language,
            personality=await self._get_user_personality(user_id),
        )
        self._count(settled.outcome)
        if settled.target is None:
            spent = settled.spent
            await self._track_skip_tokens(
                user_id,
                spent.decision_tokens_in,
                spent.decision_tokens_out,
                spent.decision_tokens_cache,
                spent.decision_tokens_cache_write,
                spent.billing_records,
            )
        return settled.target

    async def _resolve_interest_for_enrichment(
        self,
        user_id: UUID,
        topic: str,
    ) -> tuple[UUID | None, frozenset[str]]:
        """Resolve the stored interest behind an enrichment topic (ADR-135).

        Returns the keys of every story the person was already told, so the facts
        fetched leave them out exactly like the interest flow does (flow asymmetries
        are a recurring bug source, ADR-407). Best-effort: a read that fails yields
        no interest and no key.

        Args:
            user_id: User UUID.
            topic: Interest topic string from the decision.

        Returns:
            (interest_id or None, the keys of the stories already told).
        """
        try:
            async with get_db_context() as db:
                from src.domains.interests.notification_repository import (
                    InterestNotificationRepository,
                )
                from src.domains.interests.repository import InterestRepository
                from src.domains.interests.services.content_sources.story_finder import (
                    told_memory_start,
                )

                interest = await InterestRepository(db).get_by_user_and_topic_ci(user_id, topic)
                told = await InterestNotificationRepository(db).get_told_story_keys(
                    user_id, since=told_memory_start(datetime.now(UTC))
                )
                return (interest.id if interest is not None else None), told
        except Exception as e:
            logger.warning(
                "heartbeat_enrichment_resolve_failed",
                user_id=str(user_id),
                topic_length=len(topic),
                error=str(e),
                error_type=type(e).__name__,
            )
            return None, frozenset()

    async def _fetch_interest_facts(
        self,
        user_id: UUID,
        topic: str,
        user_language: str,
    ) -> tuple[str, list[str], list[str]] | None:
        """Fetch real, fresh articles for an interest-centered heartbeat (ADR-135).

        Reads the interest's STORIES — dated articles from the person's own search
        sources (ADR-407) — under a hard timeout, so the notification can propose
        something concrete instead of a vague exhortation. No model is called: a
        person no search source serves gets no facts, never a text a model made up
        and presented as some. Fail-open by contract: any failure returns None and
        the message is generated from the plain draft.

        Args:
            user_id: User UUID (the sources resolve per-user API keys).
            topic: Interest topic the decision centered on.
            user_language: User's language code.

        Returns:
            (facts text, the articles' addresses, the keys that remember them as
            told) or None.
        """
        from src.domains.interests.services.content_sources.base import StoryRequest
        from src.domains.interests.services.content_sources.story_finder import (
            InterestStoryFinder,
            SearchOutcome,
        )
        from src.domains.interests.stories import stories_as_facts, story_keys

        settings = get_settings()
        if not settings.heartbeat_interest_enrichment_enabled:
            heartbeat_enrichment_total.labels(outcome="disabled").inc()
            return None

        interest_id, told_keys = await self._resolve_interest_for_enrichment(user_id, topic)

        finder = InterestStoryFinder()
        try:
            search = await asyncio.wait_for(
                finder.find(
                    StoryRequest(
                        interest_id=(
                            str(interest_id)
                            if interest_id is not None
                            else HEARTBEAT_ENRICHMENT_CONTEXT_ID
                        ),
                        topic=topic,
                        user_id=str(user_id),
                        user_language=user_language,
                        now=datetime.now(UTC),
                        told_keys=told_keys,
                    )
                ),
                # A search of the person's own sources: no model is called,
                # so no slot lifts this bound.
                timeout=settings.heartbeat_enrichment_timeout_seconds,
            )
        except Exception as e:
            # Fail-open by contract: enrichment is a bonus, never a blocker.
            logger.warning(
                "heartbeat_enrichment_failed",
                user_id=str(user_id),
                topic_length=len(topic),
                error=str(e),
                error_type=type(e).__name__,
            )
            heartbeat_enrichment_total.labels(outcome="error").inc()
            return None
        finally:
            await finder.close()

        # What the message may cite is what its links will show and what is then
        # remembered as told: the same few stories, never more.
        stories = search.stories[: settings.interest_sources_max_links]
        if not stories:
            logger.info(
                "heartbeat_enrichment_empty",
                user_id=str(user_id),
                topic_length=len(topic),
                search_outcome=search.outcome.value,
                sources_tried=list(search.sources_tried),
                sources_blind=list(search.sources_blind),
            )
            # Sources that could not answer, or tell, are an outage: never « nothing ».
            unavailable = search.outcome is SearchOutcome.UNAVAILABLE
            heartbeat_enrichment_total.labels(outcome="error" if unavailable else "empty").inc()
            return None

        logger.info(
            "heartbeat_enrichment_succeeded",
            user_id=str(user_id),
            topic_length=len(topic),
            source=search.source,
            citations_count=len(stories),
        )
        heartbeat_enrichment_total.labels(outcome="success").inc()
        return (
            stories_as_facts(stories),
            [story.url for story in stories],
            story_keys(stories),
        )

    async def generate_content(
        self,
        user_id: UUID,
        target: HeartbeatTarget,
        user_language: str,
    ) -> ProactiveTaskResult:
        """Generate the final notification message.

        Only called when LLM decided to notify (target is not None).
        Rewrites the decision's message_draft with personality and language.
        When the decision centers on an interest (ADR-135), real facts are
        fetched first so the message proposes something concrete, and the
        sources are appended as clickable links. A message the work wrote
        (``heartbeat/work``) is sent as it is: nothing is written again.
        """
        if target.prepared_message is not None:
            return self._told(target, target.prepared_message, user_language, _Writing())
        personality = await self._get_user_personality(user_id)

        # Use the message_draft from the decision phase
        draft = target.decision.message_draft or target.decision.reason

        facts_block: str | None = None
        citations: list[str] = []
        story_keys: list[str] = []
        interest_topic = target.decision.interest_topic
        if interest_topic:
            facts = await self._fetch_interest_facts(user_id, interest_topic, user_language)
            if facts is not None:
                facts_block, citations, story_keys = facts

        try:
            message, msg_tok_in, msg_tok_out, msg_tok_cache, msg_tok_write, msg_records = (
                await generate_heartbeat_message(
                    message_draft=draft,
                    context=target.context,
                    user_language=user_language,
                    personality_instruction=personality,
                    user_id=user_id,
                    facts_block=facts_block,
                    # Opens from the conversation it lands in, unless it is urgent.
                    conversation=conversation_for(user_id, target.decision),
                )
            )
        except Exception as exc:  # noqa: BLE001 — what was spent must still be billed
            return self._failed_after_spending(target, exc)

        # Links under a message nobody wrote would pass for one.
        if citations and message.strip():
            from src.domains.interests.sources import build_sources_block

            message += build_sources_block(
                citations=citations,
                language=user_language,
                max_links=get_settings().interest_sources_max_links,
            )

        # The enrichment calls no model: the writing's spend is the message's.
        writing = _Writing(
            msg_tok_in,
            msg_tok_out,
            msg_tok_cache,
            msg_tok_write,
            msg_records,
            tuple(citations),
            tuple(story_keys),
        )
        return self._told(target, message, user_language, writing)

    @staticmethod
    def _told(
        target: HeartbeatTarget, message: str, user_language: str, writing: _Writing
    ) -> ProactiveTaskResult:
        """The notification of a target: its message, and what selecting and writing it cost.

        Args:
            target: The decision, its context, and what the selection spent.
            message: The message to send.
            user_language: The person's language.
            writing: What writing it here added (nothing for a worked message).

        Returns:
            The result the runner dispatches and bills.
        """
        total_in = target.decision_tokens_in + writing.tokens_in
        total_out = target.decision_tokens_out + writing.tokens_out
        total_cache = target.decision_tokens_cache + writing.tokens_cache
        total_cache_write = target.decision_tokens_cache_write + writing.tokens_cache_write
        records = target.billing_records + writing.billing_records

        from src.core.llm_config_helper import get_llm_config_for_agent

        settings = get_settings()
        model_name = (
            records[-1].model_name
            if records
            else get_llm_config_for_agent(settings, "heartbeat_message").model
        )

        return ProactiveTaskResult(
            success=bool(message.strip()),
            content=message,
            source=ContentSource.HEARTBEAT,
            # The audit row's primary key, decided HERE because the dispatcher
            # writes this value into the archived card's `metadata.target_id`
            # BEFORE `on_notification_sent` gets to insert the row — and the
            # feedback route (`PATCH /heartbeat/notifications/{id}`) resolves
            # the notification by exactly that value. A synthetic
            # `heartbeat_<hex>` string used to live here: parseable by nothing,
            # it made every vote from the chat a 422 the frontend swallows.
            target_id=str(uuid4()),
            tokens_in=total_in,
            tokens_out=total_out,
            tokens_cache=total_cache,
            tokens_cache_write=total_cache_write,
            model_name=model_name,
            billing_records=records,
            # What the notification is about, and how long it stays true: derived
            # by the code from what the decision cites, never asked of the model.
            title=title_of(nature_of(target.decision.sources_used), user_language),
            delivery=delivery_traits(target),
            metadata={
                "priority": target.decision.priority,
                "sources_used": target.decision.sources_used,
                "decision_reason": target.decision.reason,
                "interest_topic": target.decision.interest_topic,
                "citations": list(writing.citations),
                # The stories the facts came from: what the unified ledger remembers
                # as told, for both proactive flows (ADR-407).
                "story_keys": list(writing.story_keys),
                # P5 — loop ids surfaced this cycle, consumed by the
                # post-notification cooldown bump (on_notification_sent).
                "open_loop_ids": [
                    ol["id"] for ol in (target.context.open_loops or []) if ol.get("id")
                ],
                # ADR-276 D14 — ticket ids surfaced this cycle, consumed by
                # the post-notification cooldown bump (on_notification_sent).
                "workboard_ticket_ids": [
                    ticket["id"] for ticket in (target.context.workboard or []) if ticket.get("id")
                ],
            },
        )

    @staticmethod
    def _failed_after_spending(
        target: HeartbeatTarget,
        error: Exception,
    ) -> ProactiveTaskResult:
        """A message that could not be written, carrying what was paid for before it.

        The decision was billed by its provider when the message model failed; the
        runner bills a sweep from the result it gets back, so a raise would have
        taken its tokens with it (ADR-272). The enrichment spends nothing: it reads
        the person's own search sources (ADR-407).
        """
        logger.warning(
            "heartbeat_message_generation_failed",
            error_type=type(error).__name__,
        )
        from src.core.llm_config_helper import get_llm_config_for_agent

        records = target.billing_records
        return ProactiveTaskResult(
            success=False,
            error=f"message generation failed: {type(error).__name__}",
            source=ContentSource.HEARTBEAT,
            tokens_in=target.decision_tokens_in,
            tokens_out=target.decision_tokens_out,
            tokens_cache=target.decision_tokens_cache,
            tokens_cache_write=target.decision_tokens_cache_write,
            billing_records=records,
            model_name=(
                records[-1].model_name
                if records
                else get_llm_config_for_agent(get_settings(), "heartbeat_decision").model
            ),
        )

    async def on_feedback(
        self,
        user_id: UUID,
        target: Any,
        feedback: str,
    ) -> None:
        """Handle user feedback.

        For heartbeat, feedback is managed directly via the router
        (PATCH /heartbeat/notifications/{id}/feedback) since we have
        the notification ID in the database. The Protocol on_feedback()
        is not used here.
        """

    def _trigger(self) -> HeartbeatTrigger:
        """What woke this decision: an anticipated instant, a push, or the tick.

        Persisted on the audit row and published by the API, so the history can
        say a notification answered a meeting rather than a clock.
        """
        if self.moment is not None:
            return "moment"
        return "push" if self.wake is not None else "tick"

    async def on_notification_sent(
        self,
        user_id: UUID,
        target: HeartbeatTarget,
        result: ProactiveTaskResult,
    ) -> None:
        """Record audit trail and store conversational context.

        1. Create HeartbeatNotification record (immutable audit)
        2. Write lightweight summary to LangGraph Store for conversational
           continuity (write-only v1 — read integration in future iteration)
        """
        # 1. Create audit record via repository
        #
        # Identity, and the two joins that depend on it:
        #  - `id` IS `result.target_id` (a UUID by construction, see
        #    generate_content): the archived card carries that value, so the
        #    feedback route and `mark_proactive_feedback_submitted` both land
        #    on this row instead of matching nothing;
        #  - `run_id` is the TOKEN-TRACKING run the runner injected into the
        #    metadata before dispatch. The column documents itself as "Unique
        #    ID linking to token tracking"; storing the target_id here left
        #    `message_token_summary` unjoinable for every heartbeat.
        notification_id = _as_uuid(result.target_id)
        async with get_db_context() as db:
            from src.domains.heartbeat.repository import HeartbeatNotificationRepository

            await settle_sms_notification(db, target, user_id=user_id)
            repo = HeartbeatNotificationRepository(db)
            await repo.create(
                notification_id=notification_id,
                user_id=user_id,
                # `run_id` is UNIQUE: the fallback must stay unique too, hence
                # the notification's own identifier rather than a constant.
                run_id=str(result.metadata.get("run_id") or result.target_id or uuid4()),
                content=result.content or "",
                content_hash=hashlib.sha256((result.content or "").encode()).hexdigest(),
                sources_used=json.dumps(result.metadata.get("sources_used", [])),
                decision_reason=result.metadata.get("decision_reason"),
                priority=result.metadata.get("priority", "low"),
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                model_name=result.model_name,
                trigger=self._trigger(),
            )

            # Unified mention ledger (ADR-135): an interest-centered heartbeat
            # counts as "subject served" for BOTH proactive flows' variety.
            # Eligibility queries exclude source='heartbeat' rows; selection
            # and rarity queries include them.
            interest_topic = result.metadata.get("interest_topic")
            if interest_topic:
                from src.domains.interests.notification_repository import (
                    InterestNotificationRepository,
                )
                from src.domains.interests.repository import InterestRepository

                interest_repo = InterestRepository(db)
                interest = await interest_repo.get_by_user_and_topic_ci(user_id, interest_topic)
                if interest is not None:
                    await interest_repo.mark_notified(interest)

                    # The stories the facts came from are remembered as told, so
                    # later searches (either flow) leave them out, exactly like the
                    # interest flow (ADR-407).
                    ledger_repo = InterestNotificationRepository(db)
                    await ledger_repo.create(
                        user_id=user_id,
                        interest_id=interest.id,
                        run_id=f"hb_{result.target_id or uuid4().hex[:12]}",
                        content_hash=hashlib.sha256((result.content or "").encode()).hexdigest(),
                        source="heartbeat",
                        story_keys=result.metadata.get("story_keys") or (),
                    )
                else:
                    logger.debug(
                        "heartbeat_ledger_topic_unresolved",
                        user_id=str(user_id),
                        topic=interest_topic[:50],
                    )

            # P5 — cooldown bump: only when the delivered notification actually
            # used the OPEN_LOOPS source (fetch-time bumping would suppress
            # loops the decision LLM chose to skip).
            await bump_used_open_loops(db, user_id, result.metadata)

            # ADR-276 D14 — same doctrine again: a ticket the decision saw and
            # chose not to mention must not burn its cooldown.
            await bump_used_workboard(db, user_id, result.metadata)

            await db.commit()

        # Same doctrine once more, for a departure advice: told once the
        # notification that used it has left, so that its plan shows nothing more.
        await note_departure_told(
            target.context.departure_advice, result.metadata.get("sources_used", [])
        )
        # From now on, and for the reply window, a message of theirs may answer it.
        await note_replyable(user_id)

    async def _track_skip_tokens(
        self,
        user_id: UUID,
        tokens_in: int,
        tokens_out: int,
        tokens_cache: int,
        tokens_cache_write: int,
        billing_records: tuple[LLMBillingRecord, ...] = (),
    ) -> None:
        """Track decision phase tokens when the LLM decides to skip.

        Without this, skip decision tokens are silently lost because the runner
        bills a sweep from the content it returns, and a skip returns none. They
        are filed under the SWEEP's run — the one its reads were collected in —
        so the decision to say nothing and what it read point at one another
        (ADR-263 amendment 2026-09-27); outside a sweep, a run of their own.
        """
        from src.domains.heartbeat.billing import track_skipped_decision

        await track_skipped_decision(
            user_id,
            tokens_in,
            tokens_out,
            tokens_cache,
            tokens_cache_write,
            billing_records,
            settings_reader=get_settings,
        )

    async def _get_user_personality(self, user_id: UUID) -> str | None:
        """Get user's personality instruction for content presentation.

        Follows the same pattern as InterestProactiveTask._get_user_personality().
        """
        try:
            async with get_db_context() as db:
                from src.domains.personalities.service import PersonalityService

                service = PersonalityService(db)
                return await service.get_prompt_instruction_for_user(user_id)
        except Exception as e:
            logger.warning(
                "heartbeat_get_personality_failed",
                user_id=str(user_id),
                error=str(e),
            )
            return None
