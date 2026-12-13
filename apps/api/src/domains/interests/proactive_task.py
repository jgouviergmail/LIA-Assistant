"""
Interest Proactive Task implementation.

Implements the ProactiveTask protocol for interest-based notifications.

Flow:
1. check_eligibility: Verify user has interests_enabled, then stand aside for
   a meeting in progress and for the learned rhythm (A11 — the same two
   gates the heartbeat tick applies, because the person interrupted is the
   same person)
2. select_target: draw an interest (ADR-131, ADR-407), search what is left to
   tell about it and have it written; an interest with nothing to tell rests
   and another is drawn, a few times at most. The target is a TELLING: a pass
   that has nothing worth saying selects nothing — a skip, never a failure
3. generate_content: hand the telling over with its links and its title
4. on_feedback: Update interest weights
5. on_notification_sent: Update last_notified_at, remember the stories told

References:
    - Protocol: src/infrastructure/proactive/base.py
"""

import hashlib
import random
import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    INTEREST_NOTIFY_END_HOUR_DEFAULT,
    INTEREST_NOTIFY_MAX_PER_DAY_DEFAULT,
    INTEREST_NOTIFY_MIN_PER_DAY_DEFAULT,
    INTEREST_NOTIFY_START_HOUR_DEFAULT,
)
from src.core.exceptions import ResourceNotFoundError
from src.core.i18n import resolve_language
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.habits.tick_scoring import TickSurface, should_defer_tick_for_rhythm
from src.domains.interests.management_commands import get_managed_interest, lock_interest_actor
from src.domains.interests.models import UserInterest
from src.domains.interests.notification_repository import (
    InterestNotificationRepository,
)
from src.domains.interests.repository import InterestRepository
from src.domains.interests.schemas import InterestFeedbackRequest
from src.domains.interests.selection import SelectionConfig, select_interest
from src.domains.interests.services.content_sources.story_finder import (
    INTEREST_SURFACE,
    InterestStoryFinder,
)
from src.domains.interests.sources import build_sources_block
from src.domains.interests.stories import story_keys
from src.domains.interests.telling import InterestTelling, Reader, TellingOutcome, prepare_telling
from src.domains.moments.busy_gate import agenda_verdict
from src.domains.shared.conversation_opening import ConversationReading, read_opening_exchanges
from src.domains.shared.web_articles import plain_text
from src.domains.users.extraction_consent import invalidate_extractions
from src.domains.users.models import User
from src.infrastructure.database import get_db_context
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_habits import heartbeat_ticks_deferred_total
from src.infrastructure.observability.metrics_registry import (
    interest_selection_eligible_subjects,
    interest_selection_total,
    interest_telling_outcomes_total,
)
from src.infrastructure.proactive.base import ProactiveSelectionError, ProactiveTaskResult
from src.infrastructure.proactive.eligibility import daily_target

logger = get_logger(__name__)


class InterestProactiveTask:
    """
    Proactive task for interest-based notifications.

    Implements the ProactiveTask protocol to:
    1. Check if user is eligible (interests_enabled)
    2. Draw an interest (ADR-131, ADR-407; legacy uniform draw by setting), search
       the dated articles left to tell about it, and have ONE message written —
       or select nothing when nothing is worth telling
    3. Hand the message over with its links and its title
    4. Handle user feedback (thumbs up/down/block)

    Example:
        >>> task = InterestProactiveTask()
        >>> if await task.check_eligibility(user_id, settings, now):
        ...     target = await task.select_target(user_id)
        ...     if target:
        ...         result = await task.generate_content(user_id, target, "fr")
        ...         if result.success:
        ...             print(result.content)
    """

    task_type: str = "interest"

    #: How this sweep names its window and period for the learned-rhythm
    #: deferral — the same fields and fallbacks as its eligibility checker
    #: (pinned by ``test_proactive_task_gates``).
    tick_surface: TickSurface = TickSurface(
        task_type="interest",
        start_hour_field="interests_notify_start_hour",
        end_hour_field="interests_notify_end_hour",
        default_start_hour=INTEREST_NOTIFY_START_HOUR_DEFAULT,
        default_end_hour=INTEREST_NOTIFY_END_HOUR_DEFAULT,
        interval_setting="interest_notification_interval_minutes",
    )

    def __init__(self) -> None:
        """Initialize interest proactive task."""
        self._finder: InterestStoryFinder | None = None

    def _get_finder(self) -> InterestStoryFinder:
        """Lazy initialization of the story finder."""
        if self._finder is None:
            self._finder = InterestStoryFinder()
        return self._finder

    async def check_eligibility(
        self,
        user_id: UUID,
        user_settings: dict[str, Any],
        now: datetime,
    ) -> bool:
        """
        Check if user is eligible for interest notifications.

        Task-specific checks: the interests_enabled setting, then the two
        « not now » gates the heartbeat tick applies (A11, 2026-09-11) —
        someone in a meeting is the one person the activity cooldown reads
        as MOST available, and a tick outside the learned rhythm defers only
        when a later same-day tick can land inside a learned window. Both
        fail open. Common checks (timezone, quota, cooldown) are handled by
        EligibilityChecker.

        Args:
            user_id: User UUID
            user_settings: User settings dict
            now: Current datetime in user's timezone

        Returns:
            True when the sweep may go on to select a target now
        """
        interests_enabled = user_settings.get("interests_enabled", False)

        if not interests_enabled:
            logger.debug(
                "interest_task_user_disabled",
                user_id=str(user_id),
            )
            return False

        # ONE calendar read (cached, shared with the heartbeat's verdict),
        # two questions: in a meeting → stand aside; an event starting soon
        # → the rhythm must not hide it.
        verdict = await agenda_verdict(user_id, now, surface=self.task_type)
        if verdict is not None and verdict.busy:
            heartbeat_ticks_deferred_total.labels(
                task_type=self.task_type, day_class="unknown", reason="in_meeting"
            ).inc()
            return False
        if await should_defer_tick_for_rhythm(
            user_id,
            user_settings,
            settings,
            surface=self.tick_surface,
            imminent_event_at=verdict.next_start if verdict is not None else None,
        ):
            return False

        logger.debug(
            "interest_task_eligible",
            user_id=str(user_id),
        )

        return True

    async def select_target(
        self,
        user_id: UUID,
    ) -> InterestTelling | None:
        """
        Select what to tell the person: an interest, and the message about it.

        An interest is drawn (settings.interest_selection_mode, ADR-131/ADR-407),
        what is left to tell about it is searched, and the message is written. An
        interest with nothing to tell RESTS (``last_searched_at``) and another one
        is drawn, at most ``INTEREST_DRAWS_PER_TICK`` times: a dry search does not
        cost the person their notification. A source that cannot answer, or a
        writing that breaks, ends the pass: neither says anything about the
        interest, and the next pass asks again.

        Args:
            user_id: User UUID

        Returns:
            The telling, or None when there is nothing to tell now (a skip).

        Raises:
            ProactiveSelectionError: The pass could not find out — a source that
                serves the person did not answer, the writing broke, or a read
                failed. Filed as a failure by the runner, never as a silence
                (ADR-303).
        """
        try:
            reader = await self._reader(user_id)
            # Read when a first message is about to be written, then kept for the pass.
            conversation = _ReadOnce(partial(self._recent_exchanges, user_id))
            tried: set[UUID] = set()
            for _ in range(settings.interest_draws_per_tick):
                interest = await self._draw(user_id, tried)
                if interest is None:
                    interest_telling_outcomes_total.labels(outcome=_NOTHING_DRAWABLE).inc()
                    return None
                tried.add(interest.id)
                preparation = await prepare_telling(
                    interest,
                    reader,
                    finder=self._get_finder(),
                    now=datetime.now(UTC),
                    conversation=conversation,
                )
                # Why notifications become rarer is read on a dashboard, never guessed.
                interest_telling_outcomes_total.labels(outcome=preparation.outcome.value).inc()
                logger.info(
                    "interest_task_telling_prepared",
                    user_id=str(user_id),
                    interest_id=str(interest.id),
                    outcome=preparation.outcome.value,
                    draws=len(tried),
                )
                if preparation.outcome is TellingOutcome.TOLD:
                    return preparation.telling
                if not preparation.outcome.rests_the_interest:
                    # Logged where it broke, with its cause: the search or the writer.
                    raise ProactiveSelectionError(preparation.outcome.value)
                await self._rest(user_id, interest.id)
            return None

        except ProactiveSelectionError:
            raise
        except Exception as e:
            logger.error(
                "interest_task_select_target_failed",
                user_id=str(user_id),
                error=str(e),
                error_type=type(e).__name__,
            )
            raise ProactiveSelectionError("selection failed") from e

    async def _reader(self, user_id: UUID) -> Reader:
        """The person a telling is written for: language, zone, personality, city.

        Args:
            user_id: User UUID.

        Returns:
            What the writer and the search need to know about them.
        """
        async with get_db_context() as db:
            timezone = (
                await db.execute(select(User.timezone).where(User.id == user_id))
            ).scalar_one_or_none()
        return Reader(
            user_id=user_id,
            # A sweep has no request: the runner declared the person's language
            # around their service (ADR-323).
            language=resolve_language(),
            timezone=timezone,
            personality_instruction=await self._get_user_personality(user_id),
            locality=await _resolve_user_locality(user_id),
        )

    async def _recent_exchanges(self, user_id: UUID) -> tuple[Exchange, ...] | None:
        """Where the discussion the message lands in stands: its last exchanges.

        The opening of a telling reads them, so that a notification does not drop in
        the middle of a conversation out of nowhere (owner request 2026-12-08).

        Args:
            user_id: User UUID.

        Returns:
            The exchanges, oldest first; None when they could not be read — the writer
            is told so, never shown an empty conversation in their place. Read, filed
            and said by the door every opening notification shares, within this sweep's
            own bounds (``shared/conversation_opening``).
        """
        return await read_opening_exchanges(
            user_id,
            surface=INTEREST_SURFACE,
            limit=settings.interest_opening_exchanges,
            max_chars=settings.interest_opening_exchange_chars,
        )

    async def _draw(self, user_id: UUID, tried: Collection[UUID]) -> UserInterest | None:
        """Draw one interest this pass has not tried yet.

        Args:
            user_id: User UUID.
            tried: The interests this pass already looked at.

        Returns:
            The drawn interest, or None when none may be told now.
        """
        async with get_db_context() as db:
            if settings.interest_selection_mode != "subject_rarity":
                return await self._select_uniform(db, user_id, tried)
            return await self._select_by_share(db, user_id, tried)

    async def _rest(self, user_id: UUID, interest_id: UUID) -> None:
        """Stamp an interest that holds nothing to tell: it rests like one that was told.

        Args:
            user_id: The owner (the write is scoped to their interest).
            interest_id: The interest searched.
        """
        async with get_db_context() as db:
            await lock_interest_actor(db, user_id)
            try:
                interest = await get_managed_interest(db, user_id, interest_id, lock=True)
            except ResourceNotFoundError:
                return
            await InterestRepository(db).mark_searched(interest)
            await db.commit()

    async def _select_uniform(
        self, db: AsyncSession, user_id: UUID, tried: Collection[UUID]
    ) -> UserInterest | None:
        """The legacy draw: any interest past the fixed rest, each as likely as the others.

        Args:
            db: The selection's session.
            user_id: User UUID.
            tried: The interests this pass already looked at.

        Returns:
            The drawn interest, or None when none may be told now.
        """
        rested_before = datetime.now(UTC) - timedelta(
            hours=settings.interest_per_topic_cooldown_hours
        )
        candidates = [
            (interest, weight)
            for interest, weight in await InterestRepository(db).get_top_weighted_interests(
                user_id=user_id,
                top_percent=settings.interest_top_percent,
                min_count=1,
                exclude_in_cooldown=True,
                cooldown_hours=settings.interest_per_topic_cooldown_hours,
            )
            if interest.id not in tried
            and not (interest.last_searched_at and interest.last_searched_at > rested_before)
        ]
        if not candidates:
            logger.debug("interest_task_no_eligible_interests", user_id=str(user_id))
            return None
        selected, weight = random.choice(candidates)
        interest_selection_total.labels(mode="uniform", fail_open="false").inc()
        logger.info(
            "interest_task_target_selected",
            user_id=str(user_id),
            interest_id=str(selected.id),
            weight=round(weight, 3),
            candidates_count=len(candidates),
            selection_mode="uniform",
        )
        return selected

    async def _select_by_share(
        self, db: AsyncSession, user_id: UUID, tried: Collection[UUID]
    ) -> UserInterest | None:
        """The calibrated draw (ADR-407): tempered shares, earned score, rests of the pool.

        Args:
            db: The selection's session.
            user_id: User UUID.
            tried: The interests this pass already looked at.

        Returns:
            The drawn interest, or None when none may be told now.
        """
        result = select_interest(
            actives=await InterestRepository(db).get_scored_active_interests(user_id),
            recent_notifications=await InterestNotificationRepository(db).get_recent_servings(
                user_id=user_id, days=settings.interest_rarity_lookback_days
            ),
            now=datetime.now(UTC),
            config=SelectionConfig.from_settings(settings),
            sends_per_day=await _sends_per_day(db, user_id),
            excluded=tried,
        )
        if result is None:
            logger.debug("interest_task_no_eligible_interests", user_id=str(user_id))
            return None
        selected, debug = result

        interest_selection_total.labels(
            mode="subject_rarity", fail_open=str(debug.fail_open).lower()
        ).inc()
        interest_selection_eligible_subjects.observe(debug.eligible_subject_count)
        logger.info(
            "interest_task_target_selected",
            user_id=str(user_id),
            interest_id=str(selected.id),
            candidates_count=debug.candidates_count,
            selection_mode="subject_rarity",
            total_subjects=debug.total_subjects,
            eligible_subject_count=debug.eligible_subject_count,
            fail_open=debug.fail_open,
            topic_cooldown_hours=debug.topic_cooldown_hours,
        )
        logger.debug(
            "interest_task_subject_picked",
            user_id=str(user_id),
            subject=debug.picked_subject[:50],
        )
        return selected

    async def generate_content(
        self,
        user_id: UUID,
        target: InterestTelling,
        user_language: str,
    ) -> ProactiveTaskResult:
        """
        Hand over the telling ``select_target`` prepared.

        The message is already written (an abstention selected nothing). What is
        added here is deterministic: the links of the articles the message tells
        (ADR-131: never model-written, so an address cannot be invented), and the
        notification's title — the interest itself.

        Args:
            user_id: User UUID
            target: The telling prepared for this pass
            user_language: User's language code

        Returns:
            ProactiveTaskResult carrying the message and what writing it cost
        """
        interest, spend = target.interest, target.spend
        content = target.message + build_sources_block(
            citations=[story.url for story in target.stories],
            language=user_language,
            max_links=settings.interest_sources_max_links,
        )
        logger.info(
            "interest_task_content_generated",
            user_id=str(user_id),
            interest_id=str(interest.id),
            source=target.source,
            content_length=len(content),
            stories_told=len(target.stories),
            tokens_in=spend.tokens_in,
            tokens_out=spend.tokens_out,
        )
        return ProactiveTaskResult(
            success=True,
            content=content,
            source=target.source,
            target_id=str(interest.id),
            tokens_in=spend.tokens_in,
            tokens_out=spend.tokens_out,
            tokens_cache=spend.tokens_cache,
            tokens_cache_write=spend.tokens_cache_write,
            billing_records=spend.billing_records,
            model_name=spend.model_name,
            title=plain_text(interest.topic, settings.interest_push_title_max_chars),
            metadata={
                "interest_topic": interest.topic,
                "interest_category": interest.category,
                "source": target.source,
                "citations": [story.url for story in target.stories],
                # Token info for frontend display
                "tokens_in": spend.tokens_in,
                "tokens_out": spend.tokens_out,
                "model_name": spend.model_name,
            },
        )

    async def _get_user_personality(self, user_id: UUID) -> str | None:
        """
        Get user's personality instruction for content presentation.

        Args:
            user_id: User UUID

        Returns:
            Personality prompt instruction or None if not found
        """
        try:
            async with get_db_context() as db:
                from src.domains.personalities.service import PersonalityService

                personality_service = PersonalityService(db)
                return await personality_service.get_prompt_instruction_for_user(user_id)

        except Exception as e:
            logger.warning(
                "interest_task_get_personality_failed",
                user_id=str(user_id),
                error=str(e),
            )
            return None

    async def on_feedback(
        self,
        user_id: UUID,
        target: UserInterest,
        feedback: str,
    ) -> None:
        """
        Handle user feedback on the notification.

        The verdict goes through the one policy (``feedback_policy``, ADR-407):
        - thumbs_up: a positive sign in the bounded memory, and a sign of interest
          the score's freshness reads (``last_thumbs_up_at``)
        - thumbs_down: a negative sign in the bounded memory
        - block: status = BLOCKED

        Args:
            user_id: User UUID
            target: The interest that received feedback
            feedback: Feedback type
        """
        try:
            async with get_db_context() as db:
                repo = InterestRepository(db)
                actor = await lock_interest_actor(db, user_id)
                interest = await repo.get_by_id(target.id, lock=True)
                if not interest or interest.user_id != user_id:
                    logger.warning(
                        "interest_task_feedback_interest_not_found",
                        user_id=str(user_id),
                        interest_id=str(target.id),
                    )
                    return

                verdict = InterestFeedbackRequest.model_validate({"feedback": feedback}).feedback
                invalidate_extractions(actor)
                await repo.apply_feedback(interest, verdict)
                await db.commit()

                logger.info(
                    "interest_task_feedback_applied",
                    user_id=str(user_id),
                    interest_id=str(target.id),
                    feedback=feedback,
                    new_positive=interest.positive_signals,
                    new_negative=interest.negative_signals,
                    new_status=interest.status,
                )

        except Exception as e:
            logger.error(
                "interest_task_feedback_failed",
                user_id=str(user_id),
                interest_id=str(target.id),
                feedback=feedback,
                error=str(e),
            )

    async def on_notification_sent(
        self,
        user_id: UUID,
        target: InterestTelling,
        result: ProactiveTaskResult,
    ) -> None:
        """
        Called after notification is successfully sent.

        Updates:
        - Interest last_notified_at
        - Creates the notification record, with the stories it told: no later
          search tells them again (ADR-407)

        Args:
            user_id: User UUID
            target: The telling that was delivered
            result: The content generation result
        """
        try:
            async with get_db_context() as db:
                interest_repo = InterestRepository(db)
                notif_repo = InterestNotificationRepository(db)

                content_hash = hashlib.sha256((result.content or "").encode("utf-8")).hexdigest()

                # The TOKEN-TRACKING run the runner injected into the result
                # metadata before dispatch — the SAME value the archived card
                # carries, which is what makes this row reachable from it.
                #
                # These two used to be generated independently (here, and in
                # `runner.py` for the card), so `update_feedback_by_run_id`
                # matched zero rows forever and in silence: measured on the
                # development database on 2026-08-03, 182 notifications and not
                # one verdict, while the interest itself was updated correctly
                # so nothing looked broken. The heartbeat task already read the
                # injected value; the asymmetry between the two WAS the defect.
                #
                # The fallback keeps the historical form for callers outside the
                # runner (no injected run_id). It must stay unique: the column
                # is UNIQUE, so a constant would break the second insert.
                run_id = str(
                    result.metadata.get("run_id") or f"interest_{target.id}_{uuid.uuid4().hex[:8]}"
                )

                # Locks are taken account -> interest -> notification, as management
                # takes them. A delivered message retains its audit even if its
                # target disappeared.
                await lock_interest_actor(db, user_id)
                try:
                    interest = await get_managed_interest(db, user_id, target.id, lock=True)
                except ResourceNotFoundError:
                    interest = None
                if interest is not None:
                    await interest_repo.mark_notified(interest)
                await notif_repo.create(
                    user_id=user_id,
                    interest_id=interest.id if interest is not None else None,
                    run_id=run_id,
                    content_hash=content_hash,
                    source=result.source_name,
                    story_keys=story_keys(target.stories),
                    # Kept, not merely hashed: the settings history shows the
                    # reader what they were interrupted with, which is what
                    # makes the frequency and source controls above it
                    # answerable rather than blind.
                    content=result.content or None,
                )

                await db.commit()

                logger.info(
                    "interest_task_notification_recorded",
                    user_id=str(user_id),
                    interest_id=str(target.id),
                    run_id=run_id,
                    source=result.source_name,
                )

        except Exception as e:
            logger.error(
                "interest_task_notification_record_failed",
                user_id=str(user_id),
                interest_id=str(target.id),
                error=str(e),
            )

    async def close(self) -> None:
        """Cleanup resources."""
        if self._finder:
            await self._finder.close()
            self._finder = None


#: A draw that found no interest to tell now (every one resting): counted beside the
#: tellings' outcomes, the commonest silence.
_NOTHING_DRAWABLE: Final = "nothing_drawable"


class _ReadOnce:
    """Where the conversation stands, read when a first message is due, then kept for the pass."""

    def __init__(self, read: ConversationReading) -> None:
        """Hold the reading, not yet done.

        Args:
            read: What reads the person's last exchanges.
        """
        self._read = read
        self._done = False
        self._exchanges: tuple[Exchange, ...] | None = ()

    async def __call__(self) -> tuple[Exchange, ...] | None:
        """The last exchanges, read on the first call only."""
        if not self._done:
            self._exchanges = await self._read()
            self._done = True
        return self._exchanges


async def _sends_per_day(db: AsyncSession, user_id: UUID) -> float:
    """How many interest notifications a day this person asked for.

    Args:
        db: The selection's session.
        user_id: User UUID.

    Returns:
        The middle of the person's two bounds (the pacing's own target), from the
        instance defaults when the account cannot be read.
    """
    bounds = (
        await db.execute(
            select(User.interests_notify_min_per_day, User.interests_notify_max_per_day).where(
                User.id == user_id
            )
        )
    ).first()
    low, high = (
        (bounds[0], bounds[1])
        if bounds is not None
        else (INTEREST_NOTIFY_MIN_PER_DAY_DEFAULT, INTEREST_NOTIFY_MAX_PER_DAY_DEFAULT)
    )
    return daily_target(low, high)


async def _resolve_user_locality(user_id: Any) -> str | None:
    """Best-effort city resolution for locally-anchored content (P9).

    Flag-gated; every failure degrades to None (content falls back to the
    historical non-localized query). Uses the effective-location cascade +
    the shared reverse geocoding (Google, cached per coordinate bucket — the
    heartbeat's own path), billed under the runner's accounting.
    """
    from src.core.config import get_settings

    settings = get_settings()
    if not getattr(settings, "interests_local_anchor_enabled", False):
        return None
    try:
        from src.domains.connectors.geocoding import resolve_city_name
        from src.domains.users.models import User
        from src.domains.users.user_location_service import UserLocationService
        from src.infrastructure.database.session import get_db_context

        async with get_db_context() as db:
            user = await db.get(User, user_id)
            if user is None:
                return None
            effective = await UserLocationService(db).get_effective_location_for_proactive(user)
        return await resolve_city_name(lat=effective.lat, lon=effective.lon)
    except Exception as exc:  # noqa: BLE001 — locality is a bonus, degrade silently
        logger.debug("interest_locality_resolution_failed", error=str(exc))
        return None
