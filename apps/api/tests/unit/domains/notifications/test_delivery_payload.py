"""Every push carries one lifetime, in the form each platform reads.

With no lifetime, Firebase keeps a push four weeks for an offline device, and a phone
switched on after a weekend shows reminders of moments already past. The lifetime is
``FCM_MESSAGE_TTL_SECONDS``; past it Firebase drops the push, never what LIA archived.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from firebase_admin import messaging

from src.core.config import settings
from src.core.constants import FCM_MESSAGE_TTL_SECONDS_DEFAULT
from src.domains.notifications import delivery_payload
from src.domains.notifications.delivery_payload import (
    build_broadcast_message,
    build_message,
    push_lifetime,
)
from src.domains.notifications.service import FCMNotificationService

pytestmark = pytest.mark.unit


def _notification(occurrence: str | None = "reminder:42") -> messaging.Message:
    return build_message(
        token="device-token",
        title="Title",
        body="Body",
        data={"kind": "reminder"},
        image_url=None,
        occurrence=occurrence,
    )


def _apns_expiry(message: messaging.Message) -> int:
    assert message.apns is not None and message.apns.headers is not None
    return int(message.apns.headers["apns-expiration"])


def test_the_default_lifetime_is_a_day() -> None:
    assert settings.fcm_message_ttl_seconds == FCM_MESSAGE_TTL_SECONDS_DEFAULT
    assert push_lifetime() == timedelta(seconds=FCM_MESSAGE_TTL_SECONDS_DEFAULT)


def test_a_notification_carries_the_lifetime_on_every_platform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "fcm_message_ttl_seconds", 3600)
    before = int(datetime.now(UTC).timestamp())

    message = _notification()

    assert message.android is not None and message.android.ttl == timedelta(hours=1)
    assert message.webpush is not None and message.webpush.headers == {"TTL": "3600"}
    assert before + 3600 <= _apns_expiry(message) <= int(datetime.now(UTC).timestamp()) + 3600
    assert message.apns is not None and message.apns.headers is not None
    assert message.apns.headers["apns-collapse-id"] == "reminder:42"


def test_a_lifetime_of_zero_delivers_now_or_never(monkeypatch: pytest.MonkeyPatch) -> None:
    """APNs reads ``0`` as « once, never stored »; a past instant would be another thing."""
    monkeypatch.setattr(settings, "fcm_message_ttl_seconds", 0)

    message = _notification(occurrence=None)

    assert message.android is not None and message.android.ttl == timedelta(0)
    assert message.webpush is not None and message.webpush.headers == {"TTL": "0"}
    assert message.apns is not None and message.apns.headers == {"apns-expiration": "0"}


def _dated(expires_in: timedelta, *, urgent: bool = False) -> messaging.Message:
    return build_message(
        token="device-token",
        title="Title",
        body="Body",
        data={},
        image_url=None,
        occurrence=None,
        expires_at=datetime.now(UTC) + expires_in,
        urgent=urgent,
    )


def test_a_notification_about_a_dated_fact_does_not_outlive_it() -> None:
    """« Leave by 13:30 » shown at 19:00, on a phone that was off, says nothing true.

    Every push lived the one lifetime — a day by default — whatever it said
    (measured 2026-12-08). One that names an instant now ends with it.
    """
    message = _dated(timedelta(minutes=40))

    assert message.android is not None and message.webpush is not None
    assert timedelta(minutes=39) < message.android.ttl <= timedelta(minutes=40)
    assert 39 * 60 < int(message.webpush.headers["TTL"]) <= 40 * 60
    in_forty_minutes = int((datetime.now(UTC) + timedelta(minutes=40)).timestamp())
    assert abs(_apns_expiry(message) - in_forty_minutes) <= 2


def test_an_expiry_never_lengthens_the_lifetime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "fcm_message_ttl_seconds", 600)

    message = _dated(timedelta(hours=2))

    assert message.android is not None and message.android.ttl == timedelta(minutes=10)


def test_an_expiry_already_past_delivers_now_or_never() -> None:
    """A device reachable this second still gets it; none receives it late."""
    message = _dated(timedelta(minutes=-5))

    assert message.android is not None and message.android.ttl == timedelta(0)
    assert message.webpush is not None and message.webpush.headers["TTL"] == "0"
    assert message.apns is not None and message.apns.headers == {"apns-expiration": "0"}


def test_an_urgent_notification_says_so_to_web_push() -> None:
    """A browser may hold a normal push back on a device saving power."""
    urgent, ordinary = _dated(timedelta(hours=1), urgent=True), _notification()

    assert urgent.webpush is not None and urgent.webpush.headers["Urgency"] == "high"
    assert ordinary.webpush is not None and "Urgency" not in ordinary.webpush.headers


def test_a_broadcast_carries_the_same_lifetime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "fcm_message_ttl_seconds", 7200)

    message = build_broadcast_message(token="t", title="News", body="Body", data={})

    assert message.android is not None and message.android.ttl == timedelta(hours=2)
    assert message.webpush is not None and message.webpush.headers == {"TTL": "7200"}
    assert _apns_expiry(message) >= int(datetime.now(UTC).timestamp()) + 7200 - 1


def test_the_bound_is_firebase_s_own_maximum() -> None:
    field = type(settings).model_fields["fcm_message_ttl_seconds"]
    bounds = {type(item).__name__: item for item in field.metadata}
    assert bounds["Ge"].ge == 0
    assert bounds["Le"].le == 28 * 24 * 3600


async def test_the_broadcast_path_sends_the_built_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """The administrator's broadcast built its message by hand, with no lifetime at all."""
    sent: list[messaging.Message] = []
    monkeypatch.setattr(messaging, "send", lambda message: sent.append(message))
    monkeypatch.setattr(settings, "fcm_message_ttl_seconds", 900)
    service = FCMNotificationService(AsyncMock())
    monkeypatch.setattr(service, "_get_firebase_app", MagicMock(return_value=object()))

    await service.send_multicast(["a", "b"], "Title", "Body", {"k": "v"})

    assert [message.token for message in sent] == ["a", "b"]
    assert all(m.android is not None and m.android.ttl == timedelta(minutes=15) for m in sent)
    assert delivery_payload.push_lifetime() == timedelta(minutes=15)
