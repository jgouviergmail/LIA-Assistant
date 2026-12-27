"""Existing FCM and SSE transports, with no chat archive or channel dispatch.

A received SMS's notification opens the message on its click, and offers two buttons where
the device draws them (Task 12): « Reply » opens the answer field, « Delete » erases that
one message through the same two-step command the page uses, with the person's own
session. ntfy offers « Reply » as a page it opens — a topic never carries an act on LIA's
data. The in-app stream stays content-free: the page translates its own buttons. An
e-mail from LIA's own mailbox, when the person switched it on, carries the same notice.
"""

import json

from src.core.config import settings
from src.core.field_names import FIELD_TOAST
from src.core.i18n import resolve_language
from src.core.i18n_sms import SMS_NOTICE_ACTIONS
from src.core.i18n_types import frontend_language_code
from src.domains.ingestion.delivery_types import (
    EMAIL_DESTINATION_KEY,
    NTFY_DESTINATION_KEY,
    DeliveryDisposition,
    DeliveryResult,
)
from src.domains.notifications.ntfy_delivery import (
    NtfyBatch,
    NtfyTargetsUnreadable,
    NtfyViewAction,
    push_to_ntfy,
)
from src.domains.notifications.preferences import push_data_flag
from src.domains.notifications.service import FCMNotificationService
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.cache.user_channel import ChannelSignal, user_notifications_channel
from src.infrastructure.database.session import get_db_context
from src.infrastructure.external.ntfy_client import NtfyOutcome
from src.infrastructure.proactive.notification_email import deliver_notification_email
from src.infrastructure.scheduler.ingestion_delivery import DeliveryEnvelope


def _ntfy_result(batch: NtfyBatch) -> DeliveryResult:
    """ntfy's verdict as the outbox reads it: retried only when nothing could have arrived."""
    if batch.sent:
        return DeliveryResult(DeliveryDisposition.ACCEPTED)
    if not batch.outcomes:
        # Switched off, or no subscription left since the fan-out.
        return DeliveryResult(DeliveryDisposition.CANCELLED, "NTFY_UNAVAILABLE")
    if batch.retryable and batch.retry_after_seconds:
        return DeliveryResult(
            DeliveryDisposition.RETRYABLE, "TRANSPORT_UNAVAILABLE", batch.retry_after_seconds
        )
    if batch.retryable:
        return DeliveryResult(DeliveryDisposition.RETRYABLE, "TRANSPORT_UNAVAILABLE")
    if NtfyOutcome.NO_ANSWER in batch.outcomes:
        return DeliveryResult(DeliveryDisposition.UNKNOWN, "DELIVERY_ACK_UNKNOWN")
    return DeliveryResult(DeliveryDisposition.PERMANENT, "TRANSPORT_REFUSED")


def _device_actions(reply_url: str, language: str) -> dict[str, str]:
    """What a device push adds for its two buttons: their words and their addresses."""
    words = SMS_NOTICE_ACTIONS[language]
    base = f"{settings.api_url.rstrip('/')}{settings.api_prefix}"
    return {
        "reply_url": reply_url,
        "reply_label": words["reply"],
        "delete_label": words["delete"],
        "sms_commands_url": f"{base}/sms/commands",
    }


class IngestionTransport:
    async def send(self, envelope: DeliveryEnvelope) -> DeliveryResult:
        canonical = resolve_language(envelope.language)
        language = frontend_language_code(canonical)
        data = {
            "type": ChannelSignal.SMS_RECEIVED,
            "message_id": str(envelope.message_id),
            "occurrence_id": str(envelope.occurrence),
            "user_id": str(envelope.user_id),
            "url": f"/{language}/dashboard/sms?message={envelope.message_id}",
        }
        reply_url = f"{data['url']}&reply=1"
        if envelope.destination_key == "sse":
            redis = await get_redis_cache()
            # The open app's lists follow every arrival; the toast is the person's choice.
            live = {**data, FIELD_TOAST: envelope.toast}
            await redis.publish(user_notifications_channel(envelope.user_id), json.dumps(live))
            # Accepted by Redis is distinct from an FCM acceptance or a read.
            return DeliveryResult(DeliveryDisposition.ACCEPTED)
        if envelope.destination_key == NTFY_DESTINATION_KEY:
            try:
                batch = await push_to_ntfy(
                    envelope.user_id,
                    title=envelope.title,
                    body=envelope.body,
                    click_path=data["url"],
                    actions=(NtfyViewAction(SMS_NOTICE_ACTIONS[canonical]["reply"], reply_url),),
                )
            except NtfyTargetsUnreadable:
                # Nothing left: neither « nobody is subscribed » nor « unknown ».
                return DeliveryResult(DeliveryDisposition.RETRYABLE, "TRANSPORT_UNAVAILABLE")
            return _ntfy_result(batch)
        if envelope.destination_key == EMAIL_DESTINATION_KEY:
            # LIA's own mailbox carries the notice, as a push does: never the message. Its
            # door claims each e-mail and never sends it twice, so its verdict is final.
            left = await deliver_notification_email(
                envelope.user_id,
                title=envelope.title,
                body=envelope.body,
                run_id=None,
                language=canonical,
            )
            if left:
                return DeliveryResult(DeliveryDisposition.ACCEPTED)
            # Refused, lost on the way or broken: the mailbox did not confirm it, and its
            # own register says which. Closed here: a second e-mail is never tried.
            return DeliveryResult(DeliveryDisposition.PERMANENT, "EMAIL_NOT_CONFIRMED")
        if envelope.token is None:
            return DeliveryResult(DeliveryDisposition.CANCELLED, "DEVICE_INVALID")
        # The service's public single-device seam performs no SQL. Close the
        # unused session before network I/O rather than hold a transaction.
        async with get_db_context() as db:
            service = FCMNotificationService(db)
        result = await service.send_to_device(
            token=envelope.token,
            title=envelope.title,
            body=envelope.body,
            data={
                **data,
                **_device_actions(reply_url, canonical),
                FIELD_TOAST: push_data_flag(envelope.toast),
            },
            occurrence_key=str(envelope.occurrence),
        )
        if result.success:
            return DeliveryResult(DeliveryDisposition.ACCEPTED)
        if result.retryable:
            return DeliveryResult(
                DeliveryDisposition.RETRYABLE,
                result.error_code or "TRANSPORT_UNAVAILABLE",
                result.retry_after_seconds,
            )
        if result.token_invalid or result.error_code == "TRANSPORT_REFUSED":
            return DeliveryResult(
                DeliveryDisposition.PERMANENT, result.error_code or "DEVICE_INVALID"
            )
        return DeliveryResult(DeliveryDisposition.UNKNOWN, "DELIVERY_ACK_UNKNOWN")
