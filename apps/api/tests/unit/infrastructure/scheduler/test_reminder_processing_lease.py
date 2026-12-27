"""What happens to a reminder that the scheduler picks up but does not send.

``claim_next_due`` is a LEASE: it selects ONE row whose ``trigger_at`` has
passed, flips it to ``PROCESSING`` and the claim is committed at once, so a
second worker skips it and no row stays locked while it is notified (ADR-304).
The next tick only ever selects ``PENDING`` rows; a claim a crash abandoned is
released by ``recover_stale_processing``.

Every path out of the processing loop must therefore either finish the work,
delete the row, or RELEASE the lease. A path that just ``continue``s leaves the
row in ``PROCESSING`` for good: it is never selected again, never sent, never
cleaned up. The user set a reminder and it silently evaporates — the failure
mode is invisible by construction, since nothing errors and nothing logs a
problem.

These tests drive `process_pending_reminders` over a fully stubbed collaborator
set and assert the outcome for each exit: sent, retried, dropped, or deferred.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from prometheus_client import REGISTRY

from src.core.config import settings
from src.core.i18n_reminder_snooze import snooze_delay_label
from src.core.recurrence import RecurrenceSpec
from src.domains.notifications.preferences import ChannelChoice
from src.domains.reminders.firings import FiringOffer
from src.domains.reminders.models import ReminderStatus
from src.domains.shared.notification_events import NotificationEvent
from src.infrastructure.proactive.channel_decisions import NotificationChannels
from src.infrastructure.scheduler import reminder_notification
from src.infrastructure.scheduler.reminder_notification import (
    MAX_RETRIES,
    process_pending_reminders,
)

pytestmark = pytest.mark.unit


#: The default schedule of these doubles: a single occurrence, which is what
#: every reminder was before the recurrence lot. `next_arming` answers None for
#: it, so the historical "delivered, therefore deleted" outcome is reproduced
#: here BY THE RULE, not by a branch that reads "one-shot".
ONCE = RecurrenceSpec.model_validate(
    {
        "freq": "once",
        "interval": 1,
        "anchor_date": "2026-09-06",
        "times": {"mode": "at", "at": [{"hour": 9, "minute": 0}]},
    }
)

#: Every morning at 09:00 — the schedule a post-it could never carry.
DAILY = RecurrenceSpec.model_validate(
    {
        "freq": "daily",
        "interval": 1,
        "anchor_date": "2026-09-06",
        "times": {"mode": "at", "at": [{"hour": 9, "minute": 0}]},
    }
)


def _reminder(**overrides: Any) -> SimpleNamespace:
    """A locked reminder, exactly as the repository hands it over.

    `recurrence_spec` is the model's own property; the double exposes it so
    the scheduler reads the same attribute it reads in production.
    """
    base: dict[str, Any] = {
        "id": uuid4(),
        "user_id": uuid4(),
        "content": "acheter du pain",
        "original_message": "rappelle-moi d'acheter du pain",
        "created_at": datetime.now(UTC) - timedelta(hours=2),
        "trigger_at": datetime.now(UTC) - timedelta(minutes=1),
        "user_timezone": "Europe/Paris",
        "recurrence": ONCE.model_dump(mode="json"),
        "recurrence_spec": ONCE,
        # The lease the repository just took.
        "status": ReminderStatus.PROCESSING.value,
        "retry_count": 0,
        "notification_error": None,
        # NULL on every reminder a person created; set on a postponed copy.
        "first_asked_at": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _user(**overrides: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "id": uuid4(),
        "is_active": True,
        "language": "fr",
        "personality_id": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


class _Harness:
    """Every collaborator `process_pending_reminders` imports, stubbed."""

    def __init__(self, reminders: list[SimpleNamespace], user: SimpleNamespace | None) -> None:
        self.claimed = {reminder.id: reminder for reminder in reminders}
        self.repo = MagicMock()
        self.repo.recover_stale_processing = AsyncMock(return_value=0)
        self.repo.claim_next_due = AsyncMock(side_effect=[*reminders, None])
        self.repo.get_processing_for_update = AsyncMock(side_effect=self._still_claimed)
        self.repo.delete = AsyncMock()

        self.db = MagicMock()
        self.db.commit = AsyncMock()
        self.open_sessions = 0
        self.open_at_generation: list[int] = []

        self.user_service = MagicMock()
        self.user_service.get_user_by_id = AsyncMock(return_value=user)

        self.fcm = MagicMock()
        self.fcm.send_reminder_notification = AsyncMock(
            return_value=SimpleNamespace(success_count=1, failure_count=0)
        )

        self.blocked = False

        # The occurrence record (ADR-268 amendment 2026-11-16): stubbed, its
        # database behaviour is proved on PostgreSQL.
        self.offer: FiringOffer | None = None
        self.firings = MagicMock()
        self.firings.purge_expired = AsyncMock(return_value=0)
        self.firings.record = AsyncMock(side_effect=lambda *a, **k: self.offer)
        self.channels = AsyncMock(return_value=None)
        self.redis: _Redis | None = None
        # The person's switches for a reminder (ADR-406): every channel on by default.
        self.choice = ChannelChoice(push=True, toast=True, banner=True)
        self.archive = AsyncMock(return_value=None)
        self.generated: list[dict[str, Any]] = []

    async def _still_claimed(self, reminder_id: Any) -> SimpleNamespace | None:
        """The settlement's read: the row, only while its claim stands."""
        reminder = self.claimed.get(reminder_id)
        if reminder is None or reminder.status != ReminderStatus.PROCESSING.value:
            return None
        return reminder

    def _db_context(self) -> Any:
        """A session helper that counts what is open and commits on exit."""
        harness = self

        @asynccontextmanager
        async def _session() -> AsyncIterator[MagicMock]:
            harness.open_sessions += 1
            try:
                yield harness.db
                await harness.db.commit()
            finally:
                harness.open_sessions -= 1

        return _session

    async def _generate(self, **kwargs: Any) -> SimpleNamespace:
        self.open_at_generation.append(self.open_sessions)
        self.generated.append(kwargs)
        return SimpleNamespace(
            message="N'oublie pas le pain",
            tokens_in=0,
            tokens_out=0,
            tokens_cache=0,
            model_name="",
        )

    def patches(self) -> list[Any]:
        module = "src.infrastructure.scheduler.reminder_notification"
        return [
            patch("src.infrastructure.database.session.get_db_context", self._db_context()),
            patch("src.domains.reminders.repository.ReminderRepository", return_value=self.repo),
            patch("src.domains.users.service.UserService", return_value=self.user_service),
            patch("src.domains.personalities.service.PersonalityService", MagicMock()),
            patch(
                "src.domains.notifications.service.FCMNotificationService", return_value=self.fcm
            ),
            patch(
                "src.domains.usage_limits.service.UsageLimitService.is_user_blocked_for_llm",
                AsyncMock(side_effect=lambda *a, **k: self.blocked),
            ),
            patch(
                "src.infrastructure.cache.redis.get_redis_cache",
                AsyncMock(side_effect=lambda: self.redis),
            ),
            patch(
                "src.domains.reminders.firing_service.ReminderFiringService",
                return_value=self.firings,
            ),
            patch(f"{module}.get_relevant_memories", AsyncMock(return_value=[])),
            patch(f"{module}.generate_reminder_message", AsyncMock(side_effect=self._generate)),
            # Delivery and lease settlement stay real; these two notification sinks
            # belong to their own tests, not this scheduler's in-memory sessions.
            patch(
                "src.infrastructure.proactive.notification.send_notification_to_channels",
                self.channels,
            ),
            patch(f"{module}._archive", self.archive),
            patch(f"{module}.decide_channels_now", AsyncMock(side_effect=self._channels)),
        ]

    async def _channels(self, user_id: Any, event: NotificationEvent) -> NotificationChannels:
        return NotificationChannels(event, self.choice)


class _Redis:
    """The person's real-time channel, recording what is published on it."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str]] = []

    async def publish(self, channel: str, payload: str) -> None:
        self.published.append((channel, payload))


async def _run(harness: _Harness) -> dict[str, Any]:
    """Execute the scheduler pass under the stubbed collaborators."""
    stack = harness.patches()
    for entered in stack:
        entered.start()
    try:
        return await process_pending_reminders()
    finally:
        for entered in reversed(stack):
            entered.stop()


class TestNothingDue:
    async def test_empty_batch_does_no_work(self) -> None:
        harness = _Harness([], _user())

        stats = await _run(harness)

        assert stats == {"processed": 0, "notified": 0, "failed": 0, "skipped": 0}
        harness.repo.delete.assert_not_awaited()


class TestLeaseIsAlwaysResolved:
    """The invariant: no reminder may stay PROCESSING after the pass."""

    async def test_a_rate_limited_user_keeps_their_reminder_for_the_next_tick(self) -> None:
        """The block is TEMPORARY; the reminder must survive it.

        Left in PROCESSING, this reminder would never be selected again — a
        user who happened to hit their LLM budget at the wrong minute would
        lose the reminder outright, with no error anywhere.
        """
        reminder = _reminder()
        user = _user(id=reminder.user_id)
        harness = _Harness([reminder], user)
        harness.blocked = True

        stats = await _run(harness)

        assert stats["skipped"] == 1
        assert stats["notified"] == 0
        harness.repo.delete.assert_not_awaited()
        assert (
            reminder.status == ReminderStatus.PENDING.value
        ), "the lease was not released — this reminder can never fire again"

    async def test_an_inactive_user_keeps_their_reminder_rather_than_a_dangling_lease(
        self,
    ) -> None:
        """Deactivation is reversible; deletion is the purge's job, not ours."""
        reminder = _reminder()
        user = _user(id=reminder.user_id, is_active=False)
        harness = _Harness([reminder], user)

        stats = await _run(harness)

        assert stats["skipped"] == 1
        harness.repo.delete.assert_not_awaited()
        assert reminder.status == ReminderStatus.PENDING.value

    async def test_an_orphan_reminder_is_deleted_not_left_behind(self) -> None:
        """No user means no recipient: the row is dead weight, drop it."""
        reminder = _reminder()
        harness = _Harness([reminder], None)

        stats = await _run(harness)

        assert stats["skipped"] == 1
        harness.repo.delete.assert_awaited_once_with(reminder)


class TestNominalDelivery:
    async def test_a_sent_one_shot_reminder_is_deleted(self) -> None:
        """The historical behaviour, now reached by the general rule.

        `next_arming` answers None for a consumed single occurrence, and None
        is what the scheduler reads as "delete". Nothing in the loop asks
        whether the reminder repeats.
        """
        reminder = _reminder()
        user = _user(id=reminder.user_id)
        harness = _Harness([reminder], user)

        stats = await _run(harness)

        assert stats == {"processed": 1, "notified": 1, "failed": 0, "skipped": 0}
        harness.repo.delete.assert_awaited_once_with(reminder)
        harness.db.commit.assert_awaited()

    async def test_the_notification_carries_the_localized_title_and_the_bell(self) -> None:
        reminder = _reminder()
        user = _user(id=reminder.user_id, language="zh-CN")
        harness = _Harness([reminder], user)

        await _run(harness)

        kwargs = harness.fcm.send_reminder_notification.await_args.kwargs
        assert kwargs["title"] == "提醒"  # not the English fallback
        assert kwargs["body"].startswith("🔔 ")
        assert kwargs["reminder_id"] == str(reminder.id)


class TestFailureRetryLadder:
    async def test_a_first_failure_is_returned_to_the_queue(self) -> None:
        reminder = _reminder(retry_count=0)
        user = _user(id=reminder.user_id)
        harness = _Harness([reminder], user)
        harness.fcm.send_reminder_notification = AsyncMock(side_effect=RuntimeError("fcm down"))

        stats = await _run(harness)

        assert stats["failed"] == 0
        assert reminder.retry_count == 1
        assert reminder.status == ReminderStatus.PENDING.value
        assert reminder.notification_error == "fcm down"
        harness.repo.delete.assert_not_awaited()

    async def test_the_last_allowed_failure_drops_a_one_shot_reminder(self) -> None:
        """Past MAX_RETRIES the row is deleted rather than retried forever."""
        reminder = _reminder(retry_count=MAX_RETRIES - 1)
        user = _user(id=reminder.user_id)
        harness = _Harness([reminder], user)
        harness.fcm.send_reminder_notification = AsyncMock(side_effect=RuntimeError("fcm down"))

        stats = await _run(harness)

        assert stats["failed"] == 1
        assert reminder.retry_count == MAX_RETRIES
        harness.repo.delete.assert_awaited_once_with(reminder)


class TestBatchIsolation:
    async def test_one_failing_reminder_does_not_stop_the_others(self) -> None:
        """A batch is not transactional: a bad row must not swallow good ones."""
        failing = _reminder(content="échoue")
        healthy = _reminder(content="passe")
        user = _user(id=failing.user_id)
        harness = _Harness([failing, healthy], user)

        calls: list[Any] = []

        async def send(**kwargs: Any) -> Any:
            calls.append(kwargs)
            if len(calls) == 1:
                raise RuntimeError("fcm down")
            return SimpleNamespace(success_count=1, failure_count=0)

        harness.fcm.send_reminder_notification = AsyncMock(side_effect=send)

        stats = await _run(harness)

        assert stats["processed"] == 2
        assert stats["notified"] == 1
        assert failing.status == ReminderStatus.PENDING.value
        harness.repo.delete.assert_awaited_once_with(healthy)


class TestARecurringReminderSurvivesItsOccurrence:
    """The whole point of the lot: the row outlives the notification.

    Each of these was a defect waiting to happen. The re-arm is the feature;
    the two others are damage the feature would have caused.
    """

    async def test_a_sent_recurring_reminder_is_rearmed_not_deleted(self) -> None:
        reminder = _reminder(recurrence=DAILY.model_dump(mode="json"), recurrence_spec=DAILY)
        user = _user(id=reminder.user_id)
        harness = _Harness([reminder], user)
        previous = reminder.trigger_at

        stats = await _run(harness)

        assert stats["notified"] == 1
        harness.repo.delete.assert_not_awaited()
        assert reminder.status == ReminderStatus.PENDING.value
        assert reminder.trigger_at > previous

    async def test_delivery_clears_the_failures_of_earlier_occurrences(self) -> None:
        """`retry_count` was NEVER reset, because the row always died here.

        Left alone, a reminder firing every morning would accumulate three
        failures over months and then delete itself — a schedule destroyed by
        transient errors that each recovered on the next tick.
        """
        reminder = _reminder(
            recurrence=DAILY.model_dump(mode="json"),
            recurrence_spec=DAILY,
            retry_count=MAX_RETRIES - 1,
            notification_error="fcm down last week",
        )
        user = _user(id=reminder.user_id)
        harness = _Harness([reminder], user)

        await _run(harness)

        assert reminder.retry_count == 0
        assert reminder.notification_error is None

    async def test_exhausted_retries_abandon_the_occurrence_not_the_series(self) -> None:
        """Three failures cost one morning, not the whole schedule."""
        reminder = _reminder(
            recurrence=DAILY.model_dump(mode="json"),
            recurrence_spec=DAILY,
            retry_count=MAX_RETRIES - 1,
        )
        user = _user(id=reminder.user_id)
        harness = _Harness([reminder], user)
        harness.fcm.send_reminder_notification = AsyncMock(side_effect=RuntimeError("fcm down"))
        previous = reminder.trigger_at

        stats = await _run(harness)

        assert stats["failed"] == 1
        harness.repo.delete.assert_not_awaited()
        assert reminder.trigger_at > previous
        assert reminder.status == ReminderStatus.PENDING.value
        # The reader can still see WHY the occurrence was abandoned.
        assert reminder.notification_error == "fcm down"
        # …but the counter starts again, or the next failure would be the last.
        assert reminder.retry_count == 0


class TestNoTransactionWhileNotifying:
    """ADR-304: the claim is committed before the reminder is notified."""

    async def test_the_message_is_generated_with_no_session_open(self) -> None:
        """The whole batch used to stay locked, in one transaction, through
        every model call and every push."""
        reminders = [_reminder(), _reminder()]
        harness = _Harness(reminders, _user(id=reminders[0].user_id))

        stats = await _run(harness)

        assert stats["notified"] == 2
        assert harness.open_at_generation == [0, 0]

    async def test_a_claim_gone_meanwhile_is_left_to_whoever_holds_it(self) -> None:
        """Its owner deleted the reminder while it was being notified: the
        settlement finds no claim and writes nothing."""
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.repo.get_processing_for_update = AsyncMock(return_value=None)

        stats = await _run(harness)

        assert stats["notified"] == 1
        harness.repo.delete.assert_not_awaited()

    async def test_abandoned_claims_are_released_before_anything_is_claimed(self) -> None:
        harness = _Harness([], _user())

        await _run(harness)

        harness.repo.recover_stale_processing.assert_awaited_once_with(
            settings.reminder_processing_stale_timeout_minutes
        )

    async def test_a_tick_stops_at_its_batch_limit(self) -> None:
        from src.core.constants import REMINDER_NOTIFICATION_BATCH_LIMIT

        reminders = [_reminder() for _ in range(REMINDER_NOTIFICATION_BATCH_LIMIT + 1)]
        harness = _Harness(reminders, _user(id=reminders[0].user_id))

        stats = await _run(harness)

        assert stats["processed"] == REMINDER_NOTIFICATION_BATCH_LIMIT
        assert harness.repo.claim_next_due.await_count == REMINDER_NOTIFICATION_BATCH_LIMIT


class TestTheOccurrenceTravelsWithTheNotification:
    """ADR-268 amendment 2026-11-16: every surface names the occurrence that rang."""

    @staticmethod
    def _offer(*, stoppable: bool = False) -> FiringOffer:
        return FiringOffer(
            firing_id=uuid4(),
            snoozable_until=datetime.now(UTC) + timedelta(hours=1),
            stoppable=stoppable,
        )

    async def test_each_tick_purges_closed_windows(self) -> None:
        harness = _Harness([], _user())

        await _run(harness)

        harness.firings.purge_expired.assert_awaited_once()

    async def test_a_failing_purge_never_keeps_a_reminder_from_ringing(self) -> None:
        """Measured 2026-11-16: in the recovery's transaction, a missing table
        stopped every reminder of the instance at every tick."""
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.firings.purge_expired = AsyncMock(side_effect=RuntimeError("no such table"))

        stats = await _run(harness)

        assert stats["notified"] == 1
        harness.repo.delete.assert_awaited_once_with(reminder)

    async def test_the_push_and_the_live_event_name_the_recorded_occurrence(self) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.offer = self._offer()
        harness.redis = _Redis()

        await _run(harness)

        firing = str(harness.offer.firing_id)
        snooze = harness.fcm.send_reminder_notification.await_args.kwargs["snooze"]
        assert snooze["firing_id"] == firing
        assert snooze["snooze_url"] == (
            f"{settings.api_url.rstrip('/')}{settings.api_prefix}"
            f"/reminders/firings/{firing}/snooze"
        )
        assert snooze["snooze_short_label"] == snooze_delay_label(
            settings.reminder_snooze_short_minutes, "fr"
        )
        assert snooze["snooze_long_label"] == snooze_delay_label(
            settings.reminder_snooze_long_minutes, "fr"
        )
        ((_channel, payload),) = harness.redis.published
        event = json.loads(payload)
        assert event["firing_id"] == firing
        assert event["snooze_short_minutes"] == settings.reminder_snooze_short_minutes

    @pytest.mark.parametrize("stoppable", [False, True])
    async def test_telegram_carries_the_buttons_of_the_occurrence(
        self, stoppable: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "channels_enabled", True)
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.offer = self._offer(stoppable=stoppable)

        await _run(harness)

        kwargs = harness.channels.await_args.kwargs
        assert kwargs["language"] == "fr"
        rows = kwargs["reply_markup"]["inline_keyboard"]
        pressed = [button["callback_data"] for row in rows for button in row]
        assert all(str(harness.offer.firing_id) in data for data in pressed)
        assert any(data.startswith("rmd:stop:") for data in pressed) is stoppable

    async def test_an_unrecorded_occurrence_still_rings_with_nothing_to_press(self) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.firings.record = AsyncMock(side_effect=RuntimeError("database unreachable"))
        before = REGISTRY.get_sample_value("reminder_firings_unrecorded_total") or 0.0

        stats = await _run(harness)

        assert stats["notified"] == 1
        assert harness.fcm.send_reminder_notification.await_args.kwargs["snooze"] == {}
        harness.repo.delete.assert_awaited_once_with(reminder)
        after = REGISTRY.get_sample_value("reminder_firings_unrecorded_total") or 0.0
        assert after == before + 1

    async def test_a_postponed_copy_is_announced_as_coming_back(self) -> None:
        asked = datetime.now(UTC) - timedelta(days=2)
        reminder = _reminder(first_asked_at=asked)
        harness = _Harness([reminder], _user(id=reminder.user_id))

        await _run(harness)

        (generation,) = harness.generated
        assert generation["postponed"] is True
        assert generation["created_at"] == asked

    async def test_a_reminder_the_person_created_is_not_announced_as_postponed(self) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))

        await _run(harness)

        (generation,) = harness.generated
        assert generation["postponed"] is False
        assert generation["created_at"] == reminder.created_at


class TestTheArchivedBubbleNamesItsOccurrence:
    async def test_the_metadata_carries_the_occurrence_and_its_window(self) -> None:
        reminder = _reminder()
        offer = FiringOffer(
            firing_id=uuid4(),
            snoozable_until=datetime.now(UTC) + timedelta(hours=24),
            stoppable=True,
        )
        conversations = MagicMock()
        conversations.get_or_create_conversation = AsyncMock(
            return_value=SimpleNamespace(id=uuid4())
        )
        conversations.archive_message = AsyncMock()
        harness = _Harness([], None)
        result = SimpleNamespace(run_id="reminder-run", tokens_in=0, tokens_out=0)

        with (
            patch("src.infrastructure.database.session.get_db_context", harness._db_context()),
            patch(
                "src.domains.conversations.service.ConversationService",
                return_value=conversations,
            ),
            patch.object(
                reminder_notification, "_account_reminder_spend", AsyncMock(return_value=0.0)
            ),
        ):
            await reminder_notification._archive(
                reminder,
                message="🔔 x",
                result=result,
                language="fr",
                offer=offer,
            )

        metadata = conversations.archive_message.await_args.kwargs["metadata"]
        assert metadata["firing_id"] == str(offer.firing_id)
        assert metadata["snoozable_until"] == offer.snoozable_until.isoformat()
        assert metadata["reminder_id"] == str(reminder.id)


#: LIA's own mailbox, as every delivery chain reaches it (the notification's e-mail door).
_MAILBOX = "src.infrastructure.proactive.notification_email.deliver_notification_email"


class TestThePersonsChannels:
    """A reminder takes the channels its owner switched on (ADR-406)."""

    async def test_a_push_switched_off_leaves_nothing_outside_the_app(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "channels_enabled", True)
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.choice = ChannelChoice(push=False, toast=True, banner=True)
        harness.redis = _Redis()

        stats = await _run(harness)

        assert stats["notified"] == 1
        harness.fcm.send_reminder_notification.assert_not_awaited()
        harness.channels.assert_not_awaited()  # no Telegram either
        assert len(harness.redis.published) == 1  # the open app still hears it

    @pytest.mark.parametrize("toast", [True, False])
    async def test_the_live_event_and_the_push_carry_the_same_toast_choice(
        self, toast: bool
    ) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.choice = ChannelChoice(push=True, toast=toast, banner=False)
        harness.redis = _Redis()

        await _run(harness)

        assert harness.fcm.send_reminder_notification.await_args.kwargs["toast"] is toast
        ((_channel, payload),) = harness.redis.published
        assert json.loads(payload)["toast"] is toast

    @pytest.mark.parametrize("banner", [True, False])
    async def test_the_banner_switch_reaches_the_archive(self, banner: bool) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.choice = ChannelChoice(push=True, toast=True, banner=banner)

        await _run(harness)

        assert harness.archive.await_args.kwargs["banner"] is banner

    async def test_a_reminder_switched_to_email_leaves_from_lia_s_mailbox_too(self) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        # Switched on its own: the push is off, the e-mail is on.
        harness.choice = ChannelChoice(push=False, toast=True, banner=True, email=True)
        mailbox = AsyncMock(return_value=True)

        with patch(_MAILBOX, mailbox):
            stats = await _run(harness)

        assert stats["notified"] == 1
        (sent,) = mailbox.await_args_list
        assert sent.args == (reminder.user_id,)
        # The message the chat shows, under the reminder's localized title, in the
        # person's language, naming the run that wrote it.
        assert sent.kwargs["body"] == "🔔 N'oublie pas le pain"
        assert sent.kwargs["title"] and sent.kwargs["language"] == "fr"
        assert sent.kwargs["run_id"] == harness.generated[0]["run_id"]
        harness.fcm.send_reminder_notification.assert_not_awaited()

    async def test_a_reminder_not_switched_to_email_asks_nothing_of_the_mailbox(self) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        mailbox = AsyncMock(return_value=True)

        with patch(_MAILBOX, mailbox):
            await _run(harness)

        mailbox.assert_not_awaited()

    async def test_an_email_that_did_not_leave_costs_the_reminder_nothing(self) -> None:
        reminder = _reminder()
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.choice = ChannelChoice(push=True, toast=True, banner=True, email=True)

        with patch(_MAILBOX, AsyncMock(return_value=False)):
            stats = await _run(harness)

        assert stats == {"processed": 1, "notified": 1, "failed": 0, "skipped": 0}
        harness.fcm.send_reminder_notification.assert_awaited_once()

    async def test_a_push_that_failed_leaves_no_email_its_retry_would_repeat(self) -> None:
        reminder = _reminder(retry_count=0)
        harness = _Harness([reminder], _user(id=reminder.user_id))
        harness.choice = ChannelChoice(push=True, toast=True, banner=True, email=True)
        harness.fcm.send_reminder_notification = AsyncMock(side_effect=RuntimeError("fcm down"))
        mailbox = AsyncMock(return_value=True)

        with patch(_MAILBOX, mailbox):
            await _run(harness)

        # Back in the queue: the e-mail leaves with the attempt that delivers, once.
        assert reminder.status == ReminderStatus.PENDING.value
        mailbox.assert_not_awaited()


class TestTheBannerNoticeJoinsTheArchive:
    @pytest.mark.parametrize("banner", [True, False])
    async def test_the_notice_points_at_the_archived_bubble(self, banner: bool) -> None:
        reminder = _reminder()
        archived = SimpleNamespace(id=uuid4())
        conversations = MagicMock()
        conversations.get_or_create_conversation = AsyncMock(
            return_value=SimpleNamespace(id=uuid4())
        )
        conversations.archive_message = AsyncMock(return_value=archived)
        queued = AsyncMock(return_value=True)
        harness = _Harness([], None)
        result = SimpleNamespace(run_id="reminder-run", tokens_in=0, tokens_out=0)

        with (
            patch("src.infrastructure.database.session.get_db_context", harness._db_context()),
            patch(
                "src.domains.conversations.service.ConversationService",
                return_value=conversations,
            ),
            patch.object(
                reminder_notification, "_account_reminder_spend", AsyncMock(return_value=0.0)
            ),
            patch.object(reminder_notification, "queue_notice", queued),
        ):
            await reminder_notification._archive(
                reminder, message="🔔 x", result=result, language="fr", banner=banner
            )

        if banner:
            assert queued.await_args.kwargs == {
                "user_id": reminder.user_id,
                "event": NotificationEvent.REMINDER,
                "message_id": archived.id,
            }
        else:
            queued.assert_not_awaited()
