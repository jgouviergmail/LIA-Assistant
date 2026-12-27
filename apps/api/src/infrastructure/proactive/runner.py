"""
Proactive Task Runner - Generic Orchestrator.

Orchestrates execution of proactive tasks with:
- Batch processing of eligible users
- Eligibility checking (timezone, quota, cooldown, activity)
- Task-specific content generation
- Multi-channel notification dispatch
- Token and cost tracking
- Comprehensive metrics and logging

Pattern: Template Method + Strategy
- Template Method: execute() defines the algorithm skeleton
- Strategy: ProactiveTask implementations provide specific behavior

Usage:
    >>> from src.infrastructure.proactive import ProactiveTaskRunner
    >>> from src.domains.interests.proactive_task import InterestProactiveTask
    >>>
    >>> runner = ProactiveTaskRunner(
    ...     task=InterestProactiveTask(),
    ...     eligibility_checker=interest_eligibility_checker,
    ... )
    >>> stats = await runner.execute()

References:
    - Pattern: reminder_notification.py
"""

import time
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_COST_EUR, FIELD_TOKENS_IN, FIELD_TOKENS_OUT
from src.core.i18n import language_scope, normalize_language
from src.core.llm_usage import LLMBillingRecord
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)
from src.infrastructure.proactive.admission import (
    ExemptsActivityCooldown,
    admission_scope,
    exemption_for,
)
from src.infrastructure.proactive.base import (
    ProactiveSelectionError,
    ProactiveTask,
    ProactiveTaskResult,
)
from src.infrastructure.proactive.eligibility import EligibilityChecker, EligibilityReason
from src.infrastructure.proactive.notification import NotificationDispatcher, NotificationResult
from src.infrastructure.proactive.runner_stats import (
    FAILURE_SELECTION,
    SKIP_NO_TARGET,
    SKIP_TASK_REFUSED,
    SKIP_USAGE_LIMIT,
    RunnerStats,
)
from src.infrastructure.proactive.tracking import (
    generate_proactive_run_id,
    out_of_turn_spend,
    track_proactive_tokens,
)

logger = get_logger(__name__)


def build_candidate_users_query(
    enabled_field: str | None, batch_size: int, user_ids: Sequence[UUID] | None = None
) -> Any:
    """Candidate-user selection for one proactive tick (lot 5, D-05).

    Pushes the checker's boolean feature flag into SQL — disabled users used
    to consume batch slots (323 feature_disabled checks/7d in prod) — and
    orders by ``random()`` so slot allocation is fair across ticks: the
    historical unordered ``LIMIT batch_size`` silently starved whoever
    sorted last in heap order once verified users outgrew the batch.

    The time-window prefilter was evaluated and deliberately REJECTED: a
    ``timezone(tz, now())`` SQL computation dies on a single corrupt tz row
    and would kill the whole batch — the per-user Python gate stays the
    authority (its cost is microseconds).

    Args:
        enabled_field: The User boolean column name gating this task type,
            or None to keep the historical unfiltered shape.
        batch_size: Max candidates per tick.

    Returns:
        A ``Select`` over ``User`` rows.

    Raises:
        ValueError: On an unknown ``enabled_field`` — a typo must fail
            loudly, never silently select everyone.
    """
    from sqlalchemy import func

    from src.domains.users.models import User

    conditions = [
        User.is_verified == True,  # noqa: E712 - SQLAlchemy requires ==
        User.is_active == True,  # noqa: E712
        User.deleted_at.is_(None),
    ]
    if enabled_field is not None:
        column = getattr(User, enabled_field, None)
        if column is None:
            raise ValueError(f"unknown enabled_field: {enabled_field!r}")
        conditions.append(column.is_(True))

    if user_ids is not None:
        # ADR-261: an explicit set (the wake sweep) — the random slot allocation
        # is for fairness across a whole population, not for a served event.
        conditions.append(User.id.in_(list(user_ids)))
    return select(User).where(*conditions).order_by(func.random()).limit(batch_size)


class ProactiveTaskRunner:
    """
    Generic orchestrator for proactive tasks.

    Responsibilities:
    1. Iterate over eligible users (batch processing)
    2. Check common eligibility (timezone, quota, cooldown, activity)
    3. Delegate to task-specific eligibility and target selection
    4. Generate content via task implementation
    5. Dispatch notifications (FCM + SSE + archive)
    6. Track tokens and costs
    7. Report metrics

    Configuration:
        - batch_size: Users per batch (default 50)
        - max_retries: Retries per user on failure (default 3)
        - continue_on_error: Continue if one user fails (default True)

    Example:
        >>> runner = ProactiveTaskRunner(
        ...     task=InterestProactiveTask(),
        ...     eligibility_checker=EligibilityChecker(
        ...         task_type="interest",
        ...         enabled_field="interests_enabled",
        ...         ...
        ...     ),
        ... )
        >>> stats = await runner.execute()
        >>> print(f"Sent {stats.success} notifications")
    """

    def __init__(
        self,
        task: ProactiveTask,
        eligibility_checker: EligibilityChecker | None = None,
        dispatcher: NotificationDispatcher | None = None,
        batch_size: int = 50,
        max_retries: int = 3,
        continue_on_error: bool = True,
        user_ids: Sequence[UUID] | None = None,
    ):
        """
        Initialize proactive task runner.

        Args:
            task: ProactiveTask implementation
            eligibility_checker: Optional eligibility checker (common checks)
            dispatcher: Optional notification dispatcher (defaults to new instance)
            batch_size: Users per batch (default 50)
            max_retries: Retries per user on failure (default 3)
            continue_on_error: Continue if one user fails (default True)
            user_ids: Restrict the candidates to these users (ADR-261 wake
                sweep); None keeps the random batch.
        """
        self.user_ids = list(user_ids) if user_ids is not None else None
        self.task = task
        self.eligibility_checker = eligibility_checker
        self.dispatcher = dispatcher or NotificationDispatcher()
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.continue_on_error = continue_on_error
        self.job_name = f"proactive_{task.task_type}"

    async def execute(self) -> RunnerStats:
        """
        Execute the proactive task for all eligible users.

        Main orchestration method that:
        1. Fetches eligible users in batches
        2. Processes each user through the full pipeline
        3. Tracks statistics and metrics
        4. Handles errors gracefully

        Returns:
            RunnerStats with execution statistics
        """
        start_time = time.perf_counter()
        stats = RunnerStats()

        try:
            from src.infrastructure.database.session import get_db_context

            async with get_db_context() as db:
                # Get eligible users (with locking to prevent concurrent processing)
                users = await self._get_eligible_users(db)

                if not users:
                    logger.debug(
                        "proactive_no_eligible_users",
                        task_type=self.task.task_type,
                    )
                    stats.duration_seconds = time.perf_counter() - start_time
                    self._record_metrics(stats)
                    return stats

                logger.info(
                    "proactive_batch_started",
                    task_type=self.task.task_type,
                    user_count=len(users),
                )

                # Process each user
                for user in users:
                    stats.processed += 1

                    try:
                        result = await self._process_user(user, db, stats)
                        if result:
                            stats.success += 1

                    except Exception as e:
                        stats.record_failure("unexpected_exception")
                        logger.error(
                            "proactive_user_failed",
                            task_type=self.task.task_type,
                            user_id=str(user.id),
                            error=str(e),
                            error_type=type(e).__name__,
                        )

                        if not self.continue_on_error:
                            raise

                # Final commit for any remaining changes (token tracking, etc.)
                await db.commit()

            # Record duration and metrics
            stats.duration_seconds = time.perf_counter() - start_time
            self._record_metrics(stats)

            logger.info(
                "proactive_batch_completed",
                task_type=self.task.task_type,
                **stats.to_dict(),
            )

            return stats

        except Exception as e:
            # Track error metric
            background_job_errors_total.labels(job_name=self.job_name).inc()

            # Record duration even on error
            stats.duration_seconds = time.perf_counter() - start_time
            background_job_duration_seconds.labels(job_name=self.job_name).observe(
                stats.duration_seconds
            )

            logger.error(
                "proactive_batch_failed",
                task_type=self.task.task_type,
                error=str(e),
                error_type=type(e).__name__,
                duration_seconds=round(stats.duration_seconds, 3),
            )
            raise

    async def _get_eligible_users(self, db: AsyncSession) -> list[Any]:
        """
        Get users eligible for this proactive task.

        Duplicate prevention is handled by:
        - APScheduler max_instances=1 (single job execution)
        - The checker's cooldowns, each read from its task's own settings

        Args:
            db: Database session

        Returns:
            List of User model instances
        """
        enabled_field = getattr(self.eligibility_checker, "enabled_field", None)
        query = build_candidate_users_query(
            enabled_field=enabled_field, batch_size=self.batch_size, user_ids=self.user_ids
        )
        result = await db.execute(query)
        return list(result.scalars().all())

    async def _process_user(self, user: Any, db: AsyncSession, stats: RunnerStats) -> bool:
        """
        Process a single user through the proactive task pipeline.

        Pipeline:
        1. Check common eligibility (timezone, quota, cooldown, activity)
        2. Check task-specific eligibility
        3. Select target (interest, event, etc.)
        4. Generate content
        5. Dispatch notification
        6. Track tokens
        7. Call task's on_notification_sent hook

        Args:
            user: User model instance
            db: Database session
            stats: RunnerStats to record skip/failure reasons

        Returns:
            True if notification was sent, False otherwise
        """
        now = datetime.now(UTC)
        user_settings = self._extract_user_settings(user)

        # Lazy import to avoid circular deps; isolated behind a helper so metric
        # failures never break the business logic.
        def _record_eligibility(result: str) -> None:
            with suppress(Exception):
                from src.infrastructure.observability.metrics_registry import (
                    proactive_eligibility_check_total,
                )

                proactive_eligibility_check_total.labels(
                    task_type=self.task.task_type, result=result
                ).inc()

        # 0. Usage limit check (Layer 3) — centralized via is_user_blocked_for_llm
        from src.domains.usage_limits.service import UsageLimitService

        if await UsageLimitService.is_user_blocked_for_llm(
            user.id,
            layer="proactive",
            context_log_event="proactive_user_usage_blocked",
            extra_log_fields={"task_type": self.task.task_type},
        ):
            stats.record_skip(SKIP_USAGE_LIMIT)
            _record_eligibility(SKIP_USAGE_LIMIT)
            return False

        # 1. Common eligibility checks. A refusal by the activity cooldown, the
        # last of them, may still be lifted by a task that declares an exemption:
        # asked below, inside the pass's accounting (``admission``).
        exempting = None
        if self.eligibility_checker:
            eligibility = await self.eligibility_checker.check(user, db, now)
            exempting = exemption_for(self.task, eligibility)
            if not eligibility.eligible and exempting is None:
                logger.debug(
                    "proactive_user_not_eligible",
                    task_type=self.task.task_type,
                    user_id=str(user.id),
                    reason=eligibility.reason.value,
                    details=eligibility.details,
                )
                stats.record_skip(eligibility.reason.value)
                _record_eligibility(eligibility.reason.value)
                return False

            # 1b. Pacing: a task with daily bounds spreads them over its
            # window. One without (the heartbeat, ADR-328) is never paced:
            # every tick, push wake and moment reaches the task's own decision,
            # and the hard gates above still bound it.
            if self.eligibility_checker.has_daily_bounds:
                should_send, debug_info = await self._paced_decision(
                    self.eligibility_checker, user, db, now
                )
                logger.info(
                    "proactive_probabilistic_decision",
                    task_type=self.task.task_type,
                    user_id=str(user.id),
                    **debug_info,
                )
                if not should_send:
                    stats.record_skip("probabilistic_skip")
                    _record_eligibility("probabilistic_skip")
                    return False

        # The correlation key is minted HERE, before the first source opens,
        # and the consultation collector is published around everything the
        # task does for this account — its own eligibility, selection,
        # generation and dispatch. It used to open around ``generate_content``
        # alone, on the premise that this is where the sources open; the
        # heartbeat opens its thirteen in ``select_target`` (the aggregator
        # runs before the decision), so its reads were filed under nothing:
        # 31 notifications in 30 days and not one ``heartbeat:*`` row, and a
        # sweep that decided to say nothing had no collector at all (measured
        # 2026-09-11 — the silence ADR-263 lot 4 was written to end). Task
        # eligibility is inside too: the in-meeting guard reads the calendar
        # there (ADR-281), and a tick that stood aside had filed nothing.
        #
        # The SPEND ledger is fed around the whole run for the same reason:
        # the heartbeat's departure advice calls Routes and its weather source
        # Google Weather from ``select_target``, on the deployment's key, and
        # a paid call made with no ambient tracker was dropped in silence
        # (2026-09-19 — not one Google row outside a chat turn). The model's
        # tokens keep their own door (``track_proactive_tokens``, same run id,
        # additive UPSERT); this tracker receives what the sources bill.
        from src.domains.agents.effects.treatment_recorder import treatment_recorder

        run_id = generate_proactive_run_id(self.task.task_type, str(user.id))
        async with (
            treatment_recorder(run_id=run_id),
            out_of_turn_spend(run_id, user.id, f"proactive_{self.task.task_type}"),
        ):
            if exempting is not None and not await self._admits_past_activity(exempting, user):
                stats.record_skip(EligibilityReason.ACTIVITY_COOLDOWN.value)
                _record_eligibility(EligibilityReason.ACTIVITY_COOLDOWN.value)
                return False

            # 2. Task-specific eligibility
            if not await self.task.check_eligibility(user.id, user_settings, now):
                logger.debug(
                    "proactive_task_eligibility_failed",
                    task_type=self.task.task_type,
                    user_id=str(user.id),
                )
                stats.record_skip(SKIP_TASK_REFUSED)
                _record_eligibility(SKIP_TASK_REFUSED)
                return False

            # Eligibility passed all checks
            _record_eligibility("eligible")
            # A sweep has no request: whatever it writes for this person without
            # an explicit language speaks theirs (ADR-323). Scoped — the sweep
            # serves its users one after the other in one task.
            with (
                language_scope(getattr(user, "language", None)),
                admission_scope(past_activity=exempting is not None),
            ):
                return await self._serve_user(user, db, stats, run_id)

    async def _admits_past_activity(self, exempting: ExemptsActivityCooldown, user: Any) -> bool:
        """Whether the task admits a pass the activity cooldown refused — said when it does.

        Args:
            exempting: The task, as the exemption it declares (``admission``).
            user: The account the pass is for.

        Returns:
            True when the pass goes on although the person is writing to LIA.
        """
        if not await exempting.exempts_from_activity_cooldown(user):
            return False
        logger.info(
            "proactive_admitted_past_activity", task_type=self.task.task_type, user_id=str(user.id)
        )
        return True

    def _count_content_source(self, result: Any) -> None:
        """Count the content source (brave, perplexity, searxng, llm_reflection…).

        ``source_name`` is an optional attribute on task-specific result
        subclasses — read with ``getattr`` so tasks that do not populate it
        (or test fakes) do not break; a metric failure never breaks the run.

        Args:
            result: The task's generated content.
        """
        source_name = getattr(result, "source_name", None)
        if not source_name:
            return
        with suppress(Exception):
            from src.infrastructure.observability.metrics_registry import (
                proactive_content_source_total,
            )

            proactive_content_source_total.labels(
                task_type=self.task.task_type, source=source_name
            ).inc()

    def _stamp_cost_metadata(self, result: Any, run_id: str, *, user_id: str) -> float:
        """Price the generation and stamp run id + token data on the result.

        Centralised so every proactive type gets token display in chat bubbles
        automatically; the archived message carries these BEFORE
        ``track_proactive_tokens`` runs.

        Args:
            result: The task's generated content (mutated: ``metadata``).
            run_id: The correlation key of this service.
            user_id: Owner, for the fallback log.

        Returns:
            The cost in euros (0.0 when unpriced).
        """
        records: tuple[LLMBillingRecord, ...] = getattr(result, "billing_records", ())
        cost_eur = sum((record.cost_eur for record in records), 0.0)
        if result.model_name and not records:
            try:
                _, cost_eur = get_cached_cost_usd_eur(
                    model=result.model_name,
                    prompt_tokens=result.tokens_in,
                    completion_tokens=result.tokens_out,
                    cached_tokens=result.tokens_cache,
                    cache_write_tokens=result.tokens_cache_write,
                )
            except Exception:
                logger.debug(
                    "proactive_cost_pre_calculation_fallback",
                    task_type=self.task.task_type,
                    user_id=user_id,
                )
        # The three figures are also read by the notification's e-mail, which leaves
        # before the run's cost row is written (``notification_email.usage_stamped_on``).
        result.metadata.update(
            {
                "run_id": run_id,
                FIELD_TOKENS_IN: result.tokens_in,
                FIELD_TOKENS_OUT: result.tokens_out,
                "tokens_cache": result.tokens_cache,
                FIELD_COST_EUR: cost_eur,
                "model_name": result.model_name,
            }
        )
        return cost_eur

    async def _serve_user(
        self, user: Any, db: AsyncSession, stats: RunnerStats, run_id: str
    ) -> bool:
        """Steps 3-7 of the pipeline for one eligible account, under the collector.

        Args:
            user: User model instance (eligibility already passed).
            db: Runner session.
            stats: RunnerStats to record skip/failure reasons.
            run_id: The correlation key every row of this service is filed under.

        Returns:
            True if notification was sent, False otherwise.
        """
        # A long-running heartbeat must not retain a revoked delivery preference.
        from src.domains.heartbeat.delivery_guard import heartbeat_delivery_current

        heartbeat_stamp: str | None = None
        if self.task.task_type == "heartbeat":
            from src.domains.heartbeat.delivery_guard import heartbeat_delivery_stamp

            heartbeat_stamp = await heartbeat_delivery_stamp(user.id)
            if heartbeat_stamp is None:
                stats.record_skip("settings_unavailable")
                return False

        # 3. Select target. The sweep's reads end their transaction first: a selection
        # waits on models (a heartbeat's work, for minutes), and a session idle in a
        # transaction meanwhile is ended by the server under the dispatch (ADR-304).
        # The accounts were read without a lock, so nothing is released but the wait.
        await db.commit()
        target = await self._select_target(user, stats)
        if target is None:
            return False

        if not await heartbeat_delivery_current(user.id, heartbeat_stamp):
            from src.domains.heartbeat.delivery_guard import abandoned_heartbeat_selection
            from src.domains.heartbeat.schemas import HeartbeatTarget

            result = (
                abandoned_heartbeat_selection(target)
                if isinstance(target, HeartbeatTarget)
                else ProactiveTaskResult.failure("SETTINGS_CHANGED")
            )
            await self._bill(user, result, target, run_id, conversation_id=None, failed=True)
            stats.record_skip("settings_changed")
            return False

        # 4. Generate content
        user_language = normalize_language(getattr(user, "language", None))
        result = await self.task.generate_content(user.id, target, user_language)

        if not result.success or not result.content:
            logger.warning(
                "proactive_content_generation_failed",
                task_type=self.task.task_type,
                user_id=str(user.id),
                target_id=result.target_id,
                error=result.error,
            )
            stats.record_failure("content_generation_failed")
            # A generation that broke after its model call still spent: billed,
            # and filed as failed (a result that spent nothing bills nothing).
            await self._bill(user, result, target, run_id, conversation_id=None, failed=True)
            return False

        if not await heartbeat_delivery_current(user.id, heartbeat_stamp):
            await self._bill(user, result, target, run_id, conversation_id=None, failed=True)
            stats.record_skip("settings_changed")
            return False

        self._count_content_source(result)

        # 4b. Cost for metadata injection. The archived message carries the
        # run id + token data BEFORE track_proactive_tokens() runs, which is
        # what makes the LEFT JOIN in get_messages_with_token_summaries()
        # resolve for history queries. The run id itself was minted above, so
        # what the sweep READ and what it COST point at each other.
        cost_eur = self._stamp_cost_metadata(result, run_id, user_id=str(user.id))

        # 5. Dispatch notification
        # The task never vetoes the push itself: the dispatcher reads the
        # person's per-event switches (push, toast, banner — ADR-406), shown and
        # set in ONE place, the notification settings. The hidden per-task
        # "{task_type}_push_enabled" column removed on 2026-08-05 (ADR-328) stays
        # removed: a switch nobody can see is how a feature goes silent.
        # CLAIMED before it leaves, SETTLED from what the dispatch reports.
        # Sending a notification is the one act of LIA's own initiative a
        # person actually experiences — and it left NO action row at all, so
        # « Actions menées de sa propre initiative » was empty by construction whatever
        # LIA did (reported from production, 2026-09-07).
        notification_result = await self._dispatch_and_settle_on_failure(
            user=user, result=result, target=target, db=db, run_id=run_id
        )

        if not notification_result.durably_delivered:
            logger.warning(
                "proactive_notification_dispatch_failed",
                task_type=self.task.task_type,
                user_id=str(user.id),
                target_id=result.target_id,
                sse_sent=notification_result.sse_sent,
            )
            stats.record_failure("dispatch_failed")
            # Written and paid for, delivered to nobody: billed all the same.
            await self._bill(
                user,
                result,
                target,
                run_id,
                conversation_id=notification_result.conversation_id,
                failed=True,
            )
            return False

        # Track per-channel notification delivery + tokens/cost (dashboard 13).
        # Failures here must never break the proactive pipeline.
        with suppress(Exception):
            from src.infrastructure.observability.metrics_registry import (
                track_proactive_notification,
            )
            from src.infrastructure.observability.metrics_registry import (
                track_proactive_tokens as metric_track_proactive_tokens,
            )

            track_proactive_notification(
                task_type=self.task.task_type,
                fcm_sent=notification_result.fcm_success > 0,
                sse_sent=notification_result.sse_sent,
                archived=notification_result.archived,
            )
            metric_track_proactive_tokens(
                task_type=self.task.task_type,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                tokens_cache=result.tokens_cache,
                cost_eur=cost_eur,
            )

        # 6. Track tokens (autonomous transaction - each component manages its own)
        tracked_run_id = await self._bill(
            user,
            result,
            target,
            run_id,
            conversation_id=notification_result.conversation_id,
            failed=False,
        )

        # 7. Call task's on_notification_sent hook
        try:
            await self.task.on_notification_sent(user.id, target, result)
        except Exception as e:
            # Non-fatal: log but continue
            logger.warning(
                "proactive_on_notification_sent_failed",
                task_type=self.task.task_type,
                user_id=str(user.id),
                error_type=type(e).__name__,
            )

        logger.info(
            "proactive_notification_sent",
            task_type=self.task.task_type,
            user_id=str(user.id),
            target_id=result.target_id,
            source=result.source_name,
            tokens_total=result.total_tokens,
            run_id=tracked_run_id or run_id,
        )

        return True

    async def _select_target(self, user: Any, stats: RunnerStats) -> Any | None:
        """Step 3 of the pipeline: the task's target, or None with why recorded.

        « Nothing to say » is a skip; « could not find out » is a failure
        (``ProactiveSelectionError``), filed apart so a broken selection never
        reads as a task that looked and stayed silent (ADR-303).

        Args:
            user: The eligible account.
            stats: RunnerStats to record the skip or the failure.

        Returns:
            The target, or None when there is none to serve.
        """
        try:
            target = await self.task.select_target(user.id)
        except ProactiveSelectionError:
            # The task logged what broke, where it broke.
            stats.record_failure(FAILURE_SELECTION)
            return None
        if target is None:
            logger.debug(
                "proactive_no_target",
                task_type=self.task.task_type,
                user_id=str(user.id),
            )
            stats.record_skip(SKIP_NO_TARGET)
        return target

    async def _dispatch_and_settle_on_failure(
        self, *, user: Any, result: Any, target: Any, db: AsyncSession, run_id: str
    ) -> NotificationResult:
        """A paid generation remains accounted when delivery raises or is cancelled."""
        try:
            from src.domains.agents.effects.out_of_turn_effects import (
                proactive_notification_effect,
            )

            async with proactive_notification_effect(
                user_id=user.id,
                run_id=run_id,
                task_type=self.task.task_type,
                # A sweep is LIA's own idea: the source its generation is billed under.
                source="proactive",
            ) as notified:
                notification_result = await self._dispatch_notification(
                    user=user,
                    result=result,
                    target=target,
                    db=db,
                    push_enabled=True,
                    run_id=run_id,
                )
                # The explicit result, never the absence of an exception: a
                # dispatch that reached no channel the person finds later — an
                # SSE event alone — is a notification nobody got (audit AC-003).
                notified.delivered = notification_result.durably_delivered
            return notification_result
        except BaseException:
            await self._bill(user, result, target, run_id, conversation_id=None, failed=True)
            raise

    async def _bill(
        self,
        user: Any,
        result: Any,
        target: Any,
        run_id: str,
        *,
        conversation_id: UUID | None,
        failed: bool,
    ) -> str | None:
        """Bill what the service of this account spent, under its run — never raises.

        Every path that reached a model call goes through here, delivered or
        not (ADR-272: a euro the provider billed is recorded whatever happened
        next), and the funnel files the run in the decision register — as
        ``failed`` when it did not deliver.

        Args:
            user: The account served.
            result: The task's generation, with the tokens it spent.
            target: What the task selected (its id names the run's session).
            run_id: The correlation key the service's reads are filed under.
            conversation_id: The conversation the notification reached, if any.
            failed: Whether the service spent without delivering.

        Returns:
            The run id when something was billed, else None.
        """
        return await track_proactive_tokens(
            user_id=user.id,
            task_type=self.task.task_type,
            target_id=result.target_id or str(getattr(target, "id", "unknown")),
            conversation_id=conversation_id,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            tokens_cache=result.tokens_cache,
            tokens_cache_write=result.tokens_cache_write,
            model_name=result.model_name,
            billing_records=getattr(result, "billing_records", ()),
            run_id=run_id,
            source="proactive",
            failed=failed,
        )

    async def _dispatch_notification(
        self,
        user: Any,
        result: ProactiveTaskResult,
        target: Any,
        db: AsyncSession,
        push_enabled: bool = True,
        run_id: str | None = None,
    ) -> NotificationResult:
        """
        Dispatch notification via all channels.

        Args:
            user: User model instance
            result: Content generation result
            target: Task target (interest, event, etc.)
            db: Database session
            push_enabled: Whether to send push notifications (FCM/Telegram).
                When False, only archive + SSE are used.
            run_id: Pre-generated run_id for token tracking linkage.
                Passed to dispatcher for inclusion in archived message metadata.

        Returns:
            NotificationResult with dispatch status
        """
        # Extract target_id for tracking
        target_id = result.target_id
        if not target_id:
            # Try to get ID from target object
            target_id = str(getattr(target, "id", "unknown"))

        return await self.dispatcher.dispatch(
            user=user,
            content=result.content or "",
            task_type=self.task.task_type,
            target_id=target_id,
            metadata=result.metadata,
            db=db,
            # What the task knows its notification is about; None leaves the
            # dispatcher the task type's own title.
            title=result.title,
            # How long it stays true, and whether it is urgent; None: the defaults.
            delivery=result.delivery,
            push_enabled=push_enabled,
            run_id=run_id,
        )

    @staticmethod
    def _calculate_elapsed_hours(
        user: Any,
        now: datetime,
        start_hour: int,
        window_hours: int,
    ) -> float:
        """
        Calculate hours elapsed since the start of the user's notification window.

        Handles timezone conversion and overnight windows (e.g., 22-9).

        Args:
            user: User model instance (for timezone)
            now: Current datetime in UTC
            start_hour: Window start hour in user timezone
            window_hours: Total window duration in hours

        Returns:
            Hours elapsed since window start (clamped to [0, window_hours])
        """
        from zoneinfo import ZoneInfo

        user_tz_str = getattr(user, "timezone", None) or "UTC"
        try:
            user_tz = ZoneInfo(user_tz_str)
        except KeyError, ValueError:
            user_tz = ZoneInfo("UTC")

        user_now = now.astimezone(user_tz)
        current_hour_float = user_now.hour + user_now.minute / 60.0

        # Calculate elapsed since start_hour (handles overnight wrapping)
        elapsed = current_hour_float - start_hour
        if elapsed < 0:
            elapsed += 24  # Overnight window: current time is past midnight

        # Clamp to [0, window_hours]
        return max(0.0, min(elapsed, float(window_hours)))

    async def _paced_decision(
        self, checker: EligibilityChecker, user: Any, db: AsyncSession, now: datetime
    ) -> tuple[bool, dict[str, Any]]:
        """Whether a task with daily bounds sends on this tick.

        The time-aware algorithm with guaranteed minimum delivery
        (``EligibilityChecker.should_send_notification``), fed with the day's
        count and the position in the person's notification window.

        Args:
            checker: The runner's checker, which has daily bounds.
            user: User model instance.
            db: Database session.
            now: Current datetime.

        Returns:
            The decision, and what it was computed from (for the log).
        """
        today_count = await self._get_today_notification_count(user, db, now)
        start_hour = getattr(user, checker.start_hour_field, 9)
        end_hour = getattr(user, checker.end_hour_field, 22)
        window_hours = (
            end_hour - start_hour if end_hour > start_hour else 24 - start_hour + end_hour
        )
        elapsed_hours = self._calculate_elapsed_hours(user, now, start_hour, window_hours)
        return checker.should_send_notification(
            user=user,
            today_count=today_count,
            window_hours=window_hours,
            elapsed_hours=elapsed_hours,
            interval_minutes=checker.interval_minutes,
        )

    def _extract_user_settings(self, user: Any) -> dict[str, Any]:
        """
        Extract user settings as dict for task eligibility check.

        Args:
            user: User model instance

        Returns:
            Dict with relevant user settings
        """
        # Extract common settings that tasks might need
        settings: dict[str, Any] = {}

        # Common fields
        for field_name in [
            "language",
            "timezone",
            "interests_enabled",
            "interests_notify_start_hour",
            "interests_notify_end_hour",
            "interests_notify_min_per_day",
            "interests_notify_max_per_day",
            # Heartbeat fields
            "heartbeat_enabled",
            "heartbeat_notify_start_hour",
            "heartbeat_notify_end_hour",
            # Habits preference (tick scoring gate, ADR-214)
            "habits_enabled",
        ]:
            if hasattr(user, field_name):
                settings[field_name] = getattr(user, field_name)

        return settings

    async def _get_today_notification_count(
        self,
        user: Any,
        db: AsyncSession,
        now: datetime,
    ) -> int:
        """
        Get count of notifications sent today for this user.

        Uses the eligibility checker's notification model if available.

        Args:
            user: User model instance
            db: Database session
            now: Current datetime

        Returns:
            Number of notifications sent today
        """
        if not self.eligibility_checker or not self.eligibility_checker.notification_model:
            return 0

        from datetime import timezone
        from zoneinfo import ZoneInfo

        from sqlalchemy import func, select

        # Get user timezone for "today" calculation
        user_tz_str = getattr(user, "timezone", None) or "UTC"
        try:
            user_tz: ZoneInfo | timezone = ZoneInfo(user_tz_str)
        except KeyError, ValueError:
            from datetime import UTC

            user_tz = UTC

        # Calculate start of today in user's timezone
        user_now = now.astimezone(user_tz)
        today_start = datetime(
            user_now.year, user_now.month, user_now.day, tzinfo=user_tz
        ).astimezone(user_tz)

        # Convert to UTC for query
        from datetime import UTC

        today_start_utc = today_start.astimezone(UTC)

        # Count notifications sent today
        model = self.eligibility_checker.notification_model
        query = select(func.count()).where(
            model.user_id == user.id,
            model.created_at >= today_start_utc,
        )
        # Same budget boundary as the eligibility checks (ADR-135): rows the
        # checker excludes from the quota must not steer the adaptive pacing.
        if self.eligibility_checker.notification_filter is not None:
            query = query.where(self.eligibility_checker.notification_filter)
        result = await db.execute(query)
        return result.scalar() or 0

    def _record_metrics(self, stats: RunnerStats) -> None:
        """
        Record Prometheus metrics for this execution.

        Emits both the generic background_job_duration_seconds (for cross-job comparison)
        and the domain-specific proactive_task_* metrics (for dashboard 13 panels).
        """
        # Generic job duration (for dashboard 06 / background jobs)
        background_job_duration_seconds.labels(job_name=self.job_name).observe(
            stats.duration_seconds
        )

        # Domain-specific proactive metrics (dashboard 13)
        try:
            from src.infrastructure.observability.metrics_registry import (
                track_proactive_task_execution,
            )

            track_proactive_task_execution(
                task_type=self.task.task_type,
                processed=stats.processed,
                success=stats.success,
                failed=stats.failed,
                skipped=stats.skipped,
                duration_seconds=stats.duration_seconds,
            )

        except ImportError:
            # Metrics not yet defined, skip
            logger.debug(
                "proactive_metrics_not_available",
                task_type=self.task.task_type,
            )


async def execute_proactive_task(
    task: ProactiveTask,
    eligibility_checker: EligibilityChecker | None = None,
    batch_size: int = 50,
    user_ids: Sequence[UUID] | None = None,
) -> RunnerStats:
    """
    Convenience function to execute a proactive task.

    Creates a runner and executes the task. Useful for scheduler jobs.

    Args:
        task: ProactiveTask implementation
        eligibility_checker: Optional eligibility checker
        batch_size: Users per batch

    Returns:
        RunnerStats with execution statistics

    Example:
        >>> # In scheduler job
        >>> async def process_interest_notifications():
        ...     return await execute_proactive_task(
        ...         task=InterestProactiveTask(),
        ...         eligibility_checker=interest_checker,
        ...     )
    """
    runner = ProactiveTaskRunner(
        task=task,
        eligibility_checker=eligibility_checker,
        batch_size=batch_size,
        user_ids=user_ids,
    )
    return await runner.execute()
