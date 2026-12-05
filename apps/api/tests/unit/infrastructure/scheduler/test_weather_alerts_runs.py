"""The weather alerts' sweep and preview, their boundaries replaced (database, client, push).

What is proven: a switched-off capability reads nothing; one person's failure never
stops the others; outside the person's hours only a CRITICAL rule or an EXTREME
official alert is sent; a fact already claimed is not sent again; a claimed fact
is settled from the delivery's explicit result, through a failure too; a preview
sends nothing and says what it could read.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.weather_alerts.evaluation import PersonAlerts, PersonEvaluation
from src.domains.weather_alerts.evaluator import (
    OfficialTrigger,
    RuleTrigger,
    RuleView,
    passes_quiet_hours,
)
from src.domains.weather_alerts.models import FiringStatus
from src.domains.weather_alerts.schemas import (
    PreviewPlaceState,
    WeatherAlertPreferencesResponse,
)
from src.domains.weather_alerts.vocabulary import (
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
)
from src.infrastructure.proactive.eligibility import is_within_hour_window
from src.infrastructure.scheduler import weather_alerts_runs as runs
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 20, 17, 30, tzinfo=UTC)


def person(*, start: int = 7, end: int = 22, enabled: bool = True) -> PersonAlerts:
    rule = RuleView(
        uuid4(),
        AlertMetric.TEMPERATURE,
        AlertOperator.AT_MOST,
        2.0,
        AlertWindow.NEXT_24H,
        AlertPlace.EVERYWHERE,
        AlertSeverity.WARNING,
    )
    user = UserFactory.create()
    user.id = uuid4()
    user.timezone = "Europe/Paris"
    user.language = "fr"
    return PersonAlerts(
        user=user,
        preferences=WeatherAlertPreferencesResponse(
            enabled=enabled,
            official_level=OfficialLevel.SEVERE,
            notify_start_hour=start,
            notify_end_hour=end,
        ),
        rules=[rule],
        rule_names={rule.id: "Vigilance gel"},
        home=(48.85, 2.35),
        position=None,
    )


def rule_trigger(alerts: PersonAlerts, severity: AlertSeverity) -> RuleTrigger:
    rule = alerts.rules[0]
    view = RuleView(
        rule.id, rule.metric, rule.operator, rule.threshold, rule.window, rule.place, severity
    )
    return RuleTrigger(view, AlertPlace.HOME, 0.5, NOW + timedelta(hours=10), f"rule:{severity}")


def official_trigger(severity: str) -> OfficialTrigger:
    alert = {
        "title": "Vigilance rouge vent",
        "severity": severity,
        "source_name": "Météo-France",
        "start": int(NOW.timestamp()),
        "end": int((NOW + timedelta(hours=8)).timestamp()),
    }
    return OfficialTrigger(alert, AlertPlace.HOME, f"official:{severity}")


@asynccontextmanager
async def fake_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSession() as db:
        yield db


class FakeFirings:
    """The firing repository: claims by key, settles by id."""

    def __init__(self) -> None:
        self.claimed: dict[str, UUID] = {}
        self.settled: dict[UUID, FiringStatus] = {}

    def __call__(self, _db: object) -> FakeFirings:
        return self

    async def claim(self, values: dict[str, object]) -> UUID | None:
        key = values["dedup_key"]
        assert isinstance(key, str)
        if key in self.claimed:
            return None
        self.claimed[key] = uuid4()
        return self.claimed[key]

    async def settle(self, firing_id: UUID, status: FiringStatus) -> bool:
        self.settled[firing_id] = status
        return True


@dataclass
class DeliveryBoundaries:
    """The deliberately replaced outbound transport and firing recorder."""

    firings: FakeFirings
    sent: list[dict[str, object]]


@pytest.fixture
def boundaries(monkeypatch: pytest.MonkeyPatch) -> DeliveryBoundaries:
    firings = FakeFirings()
    sent: list[dict[str, object]] = []

    async def send(**kwargs: object) -> bool:
        sent.append(kwargs)
        return True

    async def claim(
        alerts: PersonAlerts, trigger: RuleTrigger | OfficialTrigger, *, now: datetime
    ) -> tuple[UUID, PersonAlerts] | str:
        # SQL consent revalidation is exercised with two real sessions in the
        # integration suite. These delivery cases supply an admitted snapshot.
        preferences = alerts.preferences
        in_hours = is_within_hour_window(
            now.astimezone(alerts.zone).hour,
            preferences.notify_start_hour,
            preferences.notify_end_hour,
        )
        if not in_hours and not passes_quiet_hours(trigger):
            return "quiet_hours"
        identity = await firings.claim(runs._firing_values(alerts, trigger))
        return "already_notified" if identity is None else (identity, alerts)

    monkeypatch.setattr(runs, "get_db_context", fake_db)
    monkeypatch.setattr(runs, "_claim_notification", claim)
    monkeypatch.setattr(runs, "WeatherAlertFiringRepository", firings)
    monkeypatch.setattr(runs, "send_proactive_notification", send)
    monkeypatch.setattr(runs, "_file_act", AsyncMock())
    monkeypatch.setattr(settings, "weather_alerts_enabled", True)
    monkeypatch.setattr(runs, "is_capability_enabled", AsyncMock(return_value=True))
    return DeliveryBoundaries(firings=firings, sent=sent)


def serve_with(
    monkeypatch: pytest.MonkeyPatch,
    alerts: PersonAlerts,
    triggers: list[RuleTrigger | OfficialTrigger],
    *,
    at: datetime,
) -> None:
    client = GoogleWeatherClient(alerts.user.id)

    async def opened(_user_id: UUID, **_: object) -> tuple[PersonAlerts, GoogleWeatherClient]:
        return alerts, client

    async def evaluated(*_: object, **__: object) -> PersonEvaluation:
        return PersonEvaluation(
            triggers=triggers, states={AlertPlace.HOME: PreviewPlaceState.READ}, asked=True
        )

    monkeypatch.setattr(runs, "_open", opened)
    monkeypatch.setattr(runs, "_evaluate", evaluated)
    monkeypatch.setattr(runs, "_now", lambda: at)


class TestQuietHours:
    async def test_inside_the_hours_every_fact_is_sent(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        alerts = person()
        triggers: list[RuleTrigger | OfficialTrigger] = [
            rule_trigger(alerts, AlertSeverity.WARNING),
            official_trigger("SEVERE"),
        ]
        serve_with(monkeypatch, alerts, triggers, at=NOW)  # 18:30 in Paris
        assert await runs._serve(alerts.user.id) == "evaluated"
        assert len(boundaries.sent) == 2
        assert set(boundaries.firings.settled.values()) == {FiringStatus.DELIVERED}

    async def test_outside_the_hours_only_critical_and_extreme_pass(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        alerts = person()
        triggers: list[RuleTrigger | OfficialTrigger] = [
            rule_trigger(alerts, AlertSeverity.WARNING),
            rule_trigger(alerts, AlertSeverity.CRITICAL),
            official_trigger("SEVERE"),
            official_trigger("EXTREME"),
        ]
        # 03:00 in Paris, outside 07-22.
        serve_with(monkeypatch, alerts, triggers, at=datetime(2026, 11, 21, 2, tzinfo=UTC))
        await runs._serve(alerts.user.id)
        keys = {call["occurrence"] for call in boundaries.sent}
        assert keys == {"rule:critical", "official:EXTREME"}


class TestNotify:
    async def test_a_fact_is_told_as_the_person_s_own_instruction(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        """They set the rules: the sweep's notification is their routine's act, filed beside
        the sweep's reading of their places and its decision (both ``scheduled``)."""
        alerts = person()

        await runs._notify(alerts, rule_trigger(alerts, AlertSeverity.WARNING), run_id="r", now=NOW)

        [sent] = boundaries.sent
        assert sent["source"] == "scheduled"

    async def test_a_fact_already_claimed_is_not_sent_again(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        alerts = person()
        trigger = rule_trigger(alerts, AlertSeverity.WARNING)
        assert await runs._notify(alerts, trigger, run_id="r", now=NOW) is True
        assert await runs._notify(alerts, trigger, run_id="r", now=NOW) is False
        assert len(boundaries.sent) == 1

    async def test_a_delivery_nobody_finds_later_settles_failed(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        monkeypatch.setattr(runs, "send_proactive_notification", AsyncMock(return_value=False))
        alerts = person()
        assert (
            await runs._notify(
                alerts, rule_trigger(alerts, AlertSeverity.INFO), run_id="r", now=NOW
            )
            is False
        )
        assert list(boundaries.firings.settled.values()) == [FiringStatus.FAILED]

    async def test_a_failure_while_sending_still_settles_the_claim(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        monkeypatch.setattr(
            runs, "send_proactive_notification", AsyncMock(side_effect=RuntimeError("down"))
        )
        alerts = person()
        with pytest.raises(RuntimeError):
            await runs._notify(alerts, official_trigger("SEVERE"), run_id="r", now=NOW)
        assert list(boundaries.firings.settled.values()) == [FiringStatus.FAILED]

    async def test_a_stop_that_lands_during_the_settlement_is_not_lost(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        """The claim is settled through the stop, and the stop still ends the sweep: answered
        as an ordinary delivery, the sweep went on to the next fact and the next person."""
        settling = asyncio.Event()
        release = asyncio.Event()
        settle = boundaries.firings.settle

        async def slow_settle(firing_id: UUID, status: FiringStatus) -> bool:
            settling.set()
            await release.wait()
            return await settle(firing_id, status)

        monkeypatch.setattr(boundaries.firings, "settle", slow_settle)
        alerts = person()
        act = asyncio.create_task(
            runs._notify(alerts, rule_trigger(alerts, AlertSeverity.WARNING), run_id="r", now=NOW)
        )
        await asyncio.wait_for(settling.wait(), timeout=10)

        act.cancel()
        await asyncio.sleep(0)  # delivered while the settlement is still being written
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await act

        assert list(boundaries.firings.settled.values()) == [FiringStatus.DELIVERED]

    async def test_the_words_are_the_persons_and_the_rule_names_the_title(
        self, boundaries: DeliveryBoundaries
    ) -> None:
        alerts = person()
        await runs._notify(alerts, rule_trigger(alerts, AlertSeverity.WARNING), run_id="r", now=NOW)
        [call] = boundaries.sent
        assert call["title"] == "Vigilance gel"
        assert call["task_type"] == runs.NOTIFICATION_TASK_TYPE
        content = call["content"]
        assert isinstance(content, str)
        assert "Température" in content and "0.5°C" in content


class TestSweep:
    async def test_a_person_reached_after_operator_withdrawal_is_not_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "weather_alerts_enabled", True)
        monkeypatch.setattr(runs, "is_capability_enabled", AsyncMock(return_value=False))
        opened = AsyncMock(return_value="no_place")
        monkeypatch.setattr(runs, "_open", opened)
        assert await runs._serve(uuid4()) == "switched_off"
        opened.assert_not_awaited()

    async def test_a_switched_off_capability_reads_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(runs, "is_capability_enabled", AsyncMock(return_value=False))
        serve = AsyncMock()
        monkeypatch.setattr(runs, "_serve", serve)
        await runs.run_weather_alerts_sweep()
        serve.assert_not_awaited()

    async def test_one_persons_failure_never_stops_the_others(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        first, second = uuid4(), uuid4()
        pages = iter([[first, second], []])

        class Preferences:
            def __init__(self, _db: object) -> None:
                pass

            async def enabled_user_ids(self, *, after: UUID | None, limit: int) -> list[UUID]:
                return next(pages)

        served: list[UUID] = []

        async def serve(user_id: UUID) -> str:
            served.append(user_id)
            if user_id == first:
                raise RuntimeError("defect")
            return "evaluated"

        monkeypatch.setattr(runs, "is_capability_enabled", AsyncMock(return_value=True))
        monkeypatch.setattr(runs, "get_db_context", fake_db)
        monkeypatch.setattr(runs, "WeatherAlertPreferencesRepository", Preferences)
        monkeypatch.setattr(runs, "_serve", serve)
        await runs.run_weather_alerts_sweep()
        assert served == [first, second]


class TestPreview:
    async def test_a_preview_sends_nothing_and_says_what_it_read(
        self, monkeypatch: pytest.MonkeyPatch, boundaries: DeliveryBoundaries
    ) -> None:
        alerts = person(enabled=False)
        triggers: list[RuleTrigger | OfficialTrigger] = [
            rule_trigger(alerts, AlertSeverity.CRITICAL)
        ]
        serve_with(monkeypatch, alerts, triggers, at=NOW)
        answer = await runs.preview_weather_alerts(alerts.user.id)
        assert not isinstance(answer, str)
        assert boundaries.sent == []
        assert (answer.home, answer.position) == (
            PreviewPlaceState.READ,
            PreviewPlaceState.NO_PLACE,
        )
        [trigger] = answer.triggers
        assert (trigger.title, trigger.quiet_hours_pass, trigger.observed) == (
            "Vigilance gel",
            True,
            0.5,
        )

    async def test_a_preview_names_why_nothing_was_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def opened(_user_id: UUID, **_: object) -> str:
            return "no_place"

        monkeypatch.setattr(runs, "_open", opened)
        assert await runs.preview_weather_alerts(uuid4()) == "no_place"
