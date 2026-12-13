"""Typed Firebase payload and content-free, conservative error classification.

Every push this module builds carries one lifetime (``FCM_MESSAGE_TTL_SECONDS``), in the
form each platform reads: a duration for Android, a ``TTL`` header for web push, an
absolute expiry for APNs. Without one, Firebase keeps a push four weeks for an offline
device, and a phone switched on after a weekend shows reminders of moments already past.

A notification that names an instant ends with it (``expires_at``): « leave by 13:30 »
shown at 19:00 on a phone that was off says nothing true. The expiry only ever shortens
the lifetime, and what LIA archived in the app stays.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from firebase_admin import exceptions, messaging

from src.core.config import settings
from src.core.constants import DELIVERY_RETRY_AFTER_DEFAULT_SECONDS, FCM_WEBPUSH_ICON_PATH
from src.infrastructure.utils.retry_after import delivery_retry_delay


@dataclass(frozen=True, slots=True)
class TransportFailure:
    code: str
    invalid: bool = False
    retryable: bool = False
    retry_after_seconds: int = DELIVERY_RETRY_AFTER_DEFAULT_SECONDS


def classify_failure(error: Exception) -> TransportFailure:
    if isinstance(error, messaging.UnregisteredError | messaging.SenderIdMismatchError):
        return TransportFailure("DEVICE_INVALID", invalid=True)
    if isinstance(error, exceptions.ResourceExhaustedError):
        response = error.http_response
        delay = delivery_retry_delay(
            response.headers.get("Retry-After") if response is not None else None
        )
        return TransportFailure("TRANSPORT_QUOTA", retryable=True, retry_after_seconds=delay)
    if isinstance(
        error,
        exceptions.InvalidArgumentError
        | exceptions.PermissionDeniedError
        | exceptions.UnauthenticatedError,
    ):
        return TransportFailure("TRANSPORT_REFUSED")
    # A deadline or dropped connection can hide a successful send. Retrying
    # these here would turn an unobservable acknowledgement into duplicates.
    return TransportFailure("DELIVERY_ACK_UNKNOWN")


def push_lifetime(expires_at: datetime | None = None) -> timedelta:
    """How long Firebase keeps a push for an offline device.

    Args:
        expires_at: The instant after which the notification says nothing true any
            more, when it names one.

    Returns:
        The configured lifetime (``FCM_MESSAGE_TTL_SECONDS``), read at each build —
        shortened to what is left before ``expires_at``, and zero (« now or never »)
        once that instant has passed.
    """
    lifetime = timedelta(seconds=settings.fcm_message_ttl_seconds)
    if expires_at is None:
        return lifetime
    return max(timedelta(0), min(lifetime, expires_at - datetime.now(UTC)))


def _apns_headers(lifetime: timedelta, occurrence: str | None) -> dict[str, str]:
    """APNs reads an absolute expiry in epoch seconds; ``0`` means deliver now or never."""
    expiry = int((datetime.now(UTC) + lifetime).timestamp()) if lifetime > timedelta(0) else 0
    headers = {"apns-expiration": str(expiry)}
    if occurrence:
        headers["apns-collapse-id"] = occurrence
    return headers


def _webpush_headers(lifetime: timedelta, *, urgent: bool = False) -> dict[str, str]:
    """Web push reads its lifetime as a ``TTL`` header, in whole seconds.

    ``Urgency: high`` is added for a notification the person should see now: a
    push service may hold a normal one back on a device that is saving power.
    """
    headers = {"TTL": str(int(lifetime.total_seconds()))}
    if urgent:
        headers["Urgency"] = "high"
    return headers


def build_message(
    *,
    token: str,
    title: str,
    body: str,
    data: dict[str, str],
    image_url: str | None,
    occurrence: str | None,
    expires_at: datetime | None = None,
    urgent: bool = False,
) -> messaging.Message:
    """A notification's push, for every platform, under the one lifetime.

    Args:
        token: The device's registration token.
        title: The notification's title.
        body: The notification's text.
        data: The data the app reads when the push is opened.
        image_url: A picture shown with it, if any.
        occurrence: The thing said, collapsing its repeats on the device, if known.
        expires_at: The instant the notification stops being true, if it names one:
            the push does not outlive it.
        urgent: The person should see it now (web push ``Urgency: high``).

    Returns:
        The message to send.
    """
    lifetime = push_lifetime(expires_at)
    return messaging.Message(
        notification=messaging.Notification(title=title, body=body, image=image_url),
        data=data,
        token=token,
        android=messaging.AndroidConfig(
            priority="high",
            ttl=lifetime,
            notification=messaging.AndroidNotification(
                click_action="OPEN_CHAT", channel_id="reminders", tag=occurrence
            ),
        ),
        apns=messaging.APNSConfig(
            headers=_apns_headers(lifetime, occurrence),
            payload=messaging.APNSPayload(
                aps=messaging.Aps(
                    alert=messaging.ApsAlert(title=title, body=body), sound="default", badge=1
                )
            ),
        ),
        webpush=messaging.WebpushConfig(
            headers=_webpush_headers(lifetime, urgent=urgent),
            notification=messaging.WebpushNotification(
                title=title,
                body=body,
                icon=FCM_WEBPUSH_ICON_PATH,
                require_interaction=True,
                tag=occurrence,
            ),
        ),
    )


def build_broadcast_message(
    *, token: str, title: str, body: str, data: dict[str, str]
) -> messaging.Message:
    """An administrator's broadcast push: the platforms' defaults, under the same lifetime.

    Args:
        token: The device's registration token.
        title: The broadcast's title.
        body: The broadcast's text.
        data: The data the app reads when the push is opened.

    Returns:
        The message to send.
    """
    lifetime = push_lifetime()
    return messaging.Message(
        notification=messaging.Notification(title=title, body=body),
        data=data,
        token=token,
        android=messaging.AndroidConfig(ttl=lifetime),
        apns=messaging.APNSConfig(headers=_apns_headers(lifetime, None)),
        webpush=messaging.WebpushConfig(headers=_webpush_headers(lifetime)),
    )
