"""What a task says of its notification's delivery reaches the push — link by link.

A notification that names an instant must not outlive it on an offline device,
and one the person should see now says so to the transport. The task knows both
(``ProactiveTaskResult.delivery``); four hands carry them to the message
Firebase is given, and a hand that drops them fails nothing: the push simply
lives a day again. Each link is pinned here for that reason.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from firebase_admin import messaging
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.notifications.service import FCMNotificationService
from src.infrastructure.proactive.base import DeliveryTraits, ProactiveTaskResult
from src.infrastructure.proactive.notification import NotificationDispatcher, NotificationResult
from src.infrastructure.proactive.runner import ProactiveTaskRunner

pytestmark = pytest.mark.unit

#: An instant the first two links only carry, never compare with the clock.
AN_INSTANT = datetime(2026, 12, 8, 13, 30, tzinfo=UTC)
TRAITS = DeliveryTraits(expires_at=AN_INSTANT, urgent=True)


class TestTheRunnerHandsThemOn:
    async def _handed(self, result: ProactiveTaskResult) -> dict[str, Any]:
        dispatcher = MagicMock()
        dispatcher.dispatch = AsyncMock(return_value=NotificationResult())
        task = MagicMock()
        task.task_type = "heartbeat"
        runner = ProactiveTaskRunner(task=task, dispatcher=dispatcher)

        await runner._dispatch_notification(
            user=SimpleNamespace(id=uuid4()), result=result, target=None, db=MagicMock()
        )
        return dict(dispatcher.dispatch.await_args.kwargs)

    async def test_the_traits_a_task_names_reach_the_dispatcher(self) -> None:
        handed = await self._handed(
            ProactiveTaskResult(success=True, content="c", target_id="t", delivery=TRAITS)
        )

        assert handed["delivery"] is TRAITS

    async def test_a_result_naming_none_asks_for_the_defaults(self) -> None:
        handed = await self._handed(ProactiveTaskResult(success=True, content="c", target_id="t"))

        assert handed["delivery"] is None


class TestTheDispatcherHandsThemOn:
    async def _sent_with(self, delivery: DeliveryTraits | None) -> dict[str, Any]:
        dispatcher = NotificationDispatcher(
            fcm_enabled=True, sse_enabled=False, archive_enabled=False, channel_enabled=False
        )
        user = MagicMock()
        user.id, user.language = uuid4(), "en"
        fcm_service = MagicMock()
        fcm_service.send_to_user = AsyncMock(
            return_value=MagicMock(success_count=1, failure_count=0)
        )
        with (
            patch(
                "src.domains.notifications.service.FCMNotificationService",
                return_value=fcm_service,
            ),
            patch.object(dispatcher, "_annex_of", AsyncMock(return_value=None)),
        ):
            await dispatcher.dispatch(
                user=user,
                content="Leave by 13:30.",
                task_type="heartbeat",
                target_id=str(uuid4()),
                metadata={},
                db=AsyncMock(spec=AsyncSession),
                delivery=delivery,
            )
        return dict(fcm_service.send_to_user.await_args.kwargs)

    async def test_the_expiry_and_the_urgency_reach_the_push_service(self) -> None:
        sent = await self._sent_with(TRAITS)

        assert (sent["expires_at"], sent["urgent"]) == (AN_INSTANT, True)

    async def test_without_traits_the_push_is_asked_as_before(self) -> None:
        sent = await self._sent_with(None)

        assert "expires_at" not in sent and "urgent" not in sent


class TestThePushServiceBuildsWithThem:
    async def test_every_device_gets_a_push_that_ends_with_the_instant(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sent: list[messaging.Message] = []
        monkeypatch.setattr(messaging, "send", lambda message, **_: sent.append(message) or "id")
        monkeypatch.setattr(settings, "fcm_message_ttl_seconds", 86400)
        service = FCMNotificationService(AsyncMock())
        monkeypatch.setattr(service, "_get_firebase_app", MagicMock(return_value=object()))
        monkeypatch.setattr(
            service,
            "get_active_tokens",
            AsyncMock(return_value=[SimpleNamespace(id=uuid4(), token="device-token")]),
        )
        monkeypatch.setattr(
            service, "_publish_to_ntfy", AsyncMock(return_value=MagicMock(sent=0, failed=0))
        )
        monkeypatch.setattr(service, "repository", MagicMock(update_last_used=AsyncMock()))

        await service.send_to_user(
            uuid4(),
            "Time to leave",
            "Leave by 13:30.",
            # Taken when the test runs: an instant computed at import is minutes
            # stale by the time a full suite reaches this test.
            expires_at=datetime.now(UTC) + timedelta(minutes=40),
            urgent=True,
        )

        (message,) = sent
        assert message.android is not None and message.webpush is not None
        assert timedelta(minutes=38) < message.android.ttl <= timedelta(minutes=40)
        assert message.webpush.headers["Urgency"] == "high"
