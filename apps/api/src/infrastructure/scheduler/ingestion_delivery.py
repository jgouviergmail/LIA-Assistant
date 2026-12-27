"""Durable per-destination dispatch; SQL fences never span transport I/O."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic
from typing import Final, Protocol
from uuid import UUID, uuid4

import structlog
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.effects.scheduled_notification import (
    NotificationEffect,
    abandon_notification,
    claim_notification,
    close_notification,
)
from src.domains.ingestion.delivery_repository import (
    claim_next,
    expand_fanout,
    mark_sending,
    recover_expired_send,
    settle_delivery,
)
from src.domains.ingestion.delivery_types import (
    EMAIL_DESTINATION_KEY,
    NTFY_DESTINATION_KEY,
    DeliveryClaim,
    DeliveryDestination,
    DeliveryDisposition,
    DeliveryResult,
)
from src.domains.ingestion.models import IngestionDelivery, IngestionReceipt
from src.domains.ingestion.registry import IngestionResource
from src.domains.notifications.models import NtfySubscription, UserFCMToken
from src.domains.shared.notification_events import NotificationEvent
from src.domains.sms.notifications import SmsNotice, notice_for
from src.infrastructure.observability.metrics_ingestion import ingestion_delivery_outcomes_total
from src.infrastructure.observability.series_at_zero import export_at_zero
from src.infrastructure.proactive.channel_decisions import (
    NotificationChannels,
    decide_channels,
    queue_notice,
)

logger = structlog.get_logger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

#: Where a delivery outcome is counted: the open stream, one device, ntfy, or an e-mail.
_STREAM_DESTINATION: Final[str] = "sse"
_DEVICE_DESTINATION: Final[str] = "device"
#: The destinations that are no device and no stream, counted under their own key.
_NAMED_DESTINATIONS: Final = (NTFY_DESTINATION_KEY, EMAIL_DESTINATION_KEY)
# PhoneIngestionDeliveryUncertain reads the first « unknown » delivery (ADR-119).
export_at_zero(
    ingestion_delivery_outcomes_total,
    destination=(_STREAM_DESTINATION, _DEVICE_DESTINATION, *_NAMED_DESTINATIONS),
    outcome=(disposition.value for disposition in DeliveryDisposition),
)


@dataclass(frozen=True, slots=True)
class DeliveryEnvelope:
    user_id: UUID
    message_id: UUID
    occurrence: UUID
    destination_key: str
    device_id: UUID | None
    title: str
    body: str
    token: str | None = field(default=None, repr=False)
    language: str | None = None
    #: Whether the open app shows the arrival as a toast (ADR-406).
    toast: bool = True


class DeliveryTransport(Protocol):
    async def send(self, envelope: DeliveryEnvelope) -> DeliveryResult: ...


def _destination_label(claim: DeliveryClaim) -> str:
    """The destination a delivery outcome is counted under: the stream, a device, ntfy or
    an e-mail."""
    if claim.destination_key in _NAMED_DESTINATIONS:
        return claim.destination_key
    return _STREAM_DESTINATION if claim.device_id is None else _DEVICE_DESTINATION


class IngestionDeliveryWorker:
    def __init__(self, sessions: SessionFactory, transport: DeliveryTransport) -> None:
        self.sessions = sessions
        self.transport = transport
        self.worker = uuid4()

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncSession]:
        async with asyncio.timeout(settings.ingestion_delivery_sql_timeout_seconds):
            async with self.sessions() as db:
                yield db

    async def run_once(self, *, now: datetime | None = None, limit: int = 50) -> None:
        stamp = now or datetime.now(UTC)
        deadline = monotonic() + settings.ingestion_delivery_sweep_seconds
        for _ in range(limit):
            if monotonic() >= deadline or not await self._recover(stamp):
                break
        for _ in range(limit):
            if monotonic() >= deadline:
                break
            stamp = now or datetime.now(UTC)
            async with self._transaction() as db:
                claim = await claim_next(
                    db,
                    self.worker,
                    now=stamp,
                    lease_seconds=settings.ingestion_delivery_lease_seconds,
                    resource=IngestionResource.SMS,
                )
                await db.commit()
            if claim is None:
                break
            await self._dispatch(claim, now)

    async def _dispatch(self, claim: DeliveryClaim, now: datetime | None) -> None:
        prepared = await self._prepare(claim, now or datetime.now(UTC))
        if prepared is None:
            return
        envelope, ticket = prepared
        try:
            async with asyncio.timeout(settings.ingestion_delivery_timeout_seconds):
                result = await self.transport.send(envelope)
        except Exception as error:
            logger.warning("ingestion_transport_ack_unknown", error_type=type(error).__name__)
            result = DeliveryResult(DeliveryDisposition.UNKNOWN, "DELIVERY_ACK_UNKNOWN")
        await self._settle(claim, ticket, result, now or datetime.now(UTC))

    async def _settle(
        self,
        claim: DeliveryClaim,
        ticket: NotificationEffect,
        result: DeliveryResult,
        now: datetime,
    ) -> None:
        async with self._transaction() as db:
            settled = await settle_delivery(db, claim, result, now=now)
            if settled:
                await close_notification(
                    db, ticket, outcome=result.disposition.value, error_code=result.error_code
                )
                await self._device_result(db, claim, result, now)
            else:
                await abandon_notification(db, claim.user_id, ticket.id)
            await db.commit()
        if settled:
            ingestion_delivery_outcomes_total.labels(
                destination=_destination_label(claim), outcome=result.disposition.value
            ).inc()

    @staticmethod
    async def _device_result(
        db: AsyncSession, claim: DeliveryClaim, result: DeliveryResult, now: datetime
    ) -> None:
        if claim.device_id is None:
            return
        device = await db.get(UserFCMToken, claim.device_id)
        if device is None or device.user_id != claim.user_id:
            return
        if result.disposition == DeliveryDisposition.ACCEPTED:
            device.last_used_at = now
        elif result.error_code == "DEVICE_INVALID":
            device.is_active = False
            device.last_error = "DEVICE_INVALID"

    async def _recover(self, now: datetime) -> bool:
        async with self._transaction() as db:
            expired = await recover_expired_send(db, now=now, resource=IngestionResource.SMS)
            if expired is not None:
                await abandon_notification(db, expired.user_id, expired.effect_id)
            await db.commit()
            if expired is not None:
                ingestion_delivery_outcomes_total.labels(
                    destination=_destination_label(expired), outcome="unknown"
                ).inc()
            return expired is not None

    async def _prepare(
        self, claim: DeliveryClaim, now: datetime
    ) -> tuple[DeliveryEnvelope, NotificationEffect] | None:
        async with self._transaction() as db:
            # Reacquire through mark_sending/expand before inspecting current
            # policy: the owner fence is the send's authority linearization.
            if not await mark_sending(db, claim, now=now):
                return None
            notice = await notice_for(db, claim.user_id, claim.receipt_id)
            row = await db.get(IngestionDelivery, claim.id)
            if row is None:
                return None
            # The person's switches for a received SMS (ADR-406), read under the same
            # fence: a channel switched off since the fan-out cancels what had not left.
            channels = await decide_channels(db, claim.user_id, NotificationEvent.SMS)
            if notice is None or _switched_off(claim, channels):
                await _cancel(db, row)
                return None
            if claim.destination_key == "fanout":
                await _expand(db, claim, row, notice, channels, now)
                return None
            token = None
            if claim.device_id is not None:
                token = await _device_token(db, claim)
                if token is None:
                    await _cancel(db, row)
                    return None
            ticket = await claim_notification(
                db,
                owner=claim.user_id,
                occurrence=claim.receipt_id,
                delivery=claim.id,
                attempt=row.attempts,
                retry_of=row.effect_id,
            )
            if ticket is None:
                row.state = "unknown"
                row.last_error_code = "EFFECT_CLAIM_REFUSED"
                row.lease_owner = None
                row.lease_until = None
                await db.commit()
                return None
            row.effect_id = ticket.id
            envelope = DeliveryEnvelope(
                claim.user_id,
                notice.message_id,
                claim.receipt_id,
                claim.destination_key,
                claim.device_id,
                notice.title,
                notice.body,
                token,
                language=notice.language,
                toast=channels.toast,
            )
            await db.commit()
            return envelope, ticket


def _leaves_the_app(claim: DeliveryClaim) -> bool:
    """Whether a destination is a push: a device, or the ntfy topics (never the open app)."""
    return claim.device_id is not None or claim.destination_key == NTFY_DESTINATION_KEY


def _switched_off(claim: DeliveryClaim, channels: NotificationChannels) -> bool:
    """Whether the person's switches, as they stand now, close a destination.

    The e-mail has its own switch; a device and the ntfy topics share the push's; the
    open app always hears the arrival.
    """
    if claim.destination_key == EMAIL_DESTINATION_KEY:
        return not channels.email_allowed
    return _leaves_the_app(claim) and not channels.push_allowed()


async def _cancel(db: AsyncSession, row: IngestionDelivery) -> None:
    """Close a destination that may no longer be sent to, and release its lease."""
    row.state = "cancelled"
    row.lease_owner = None
    row.lease_until = None
    await db.commit()


async def _device_token(db: AsyncSession, claim: DeliveryClaim) -> str | None:
    """The live token of the claim's device, or None when it is gone or someone else's."""
    device = await db.get(UserFCMToken, claim.device_id, populate_existing=True)
    if device is None or device.user_id != claim.user_id or not device.is_active:
        return None
    return device.token


async def _expand(
    db: AsyncSession,
    claim: DeliveryClaim,
    row: IngestionDelivery,
    notice: SmsNotice,
    channels: NotificationChannels,
    now: datetime,
) -> None:
    """Turn the fan-out into its destinations, as the person's switches say (ADR-406).

    The open app always hears the arrival (its lists follow it; the toast is the
    person's choice); the devices and the ntfy topics only with the push on; LIA's own
    mailbox only with the e-mail on; the banner keeps the SMS until read only with the
    banner on — its notice queued in this very transaction, once (a replayed fan-out
    adds nothing).
    """
    row.state = "pending"
    row.attempts -= 1
    receipt = await db.get(IngestionReceipt, claim.receipt_id)
    if receipt is None:
        return
    targets: list[DeliveryDestination] = [DeliveryDestination("sse")]
    if channels.push_allowed():
        targets.extend(await _push_destinations(db, claim.user_id, receipt.created_at))
    if channels.email_allowed:
        targets.append(DeliveryDestination(EMAIL_DESTINATION_KEY))
    if channels.queues_notice:
        await queue_notice(
            db, user_id=claim.user_id, event=NotificationEvent.SMS, sms_message_id=notice.message_id
        )
    await db.flush()
    await expand_fanout(db, claim, tuple(targets), now=now)
    await db.commit()


async def _push_destinations(
    db: AsyncSession, user_id: UUID, arrived_at: datetime
) -> list[DeliveryDestination]:
    """The devices, then the ntfy topics, that existed when the message arrived (ADR-391)."""
    devices = (
        await db.scalars(
            select(UserFCMToken).where(
                UserFCMToken.user_id == user_id,
                UserFCMToken.is_active.is_(True),
                UserFCMToken.created_at <= arrived_at,
            )
        )
    ).all()
    subscribed = await db.scalar(
        select(
            exists().where(
                NtfySubscription.user_id == user_id,
                NtfySubscription.is_active.is_(True),
                NtfySubscription.created_at <= arrived_at,
            )
        )
    )
    return [
        *(DeliveryDestination(f"device:{device.id}", device.id) for device in devices),
        *((DeliveryDestination(NTFY_DESTINATION_KEY),) if subscribed else ()),
    ]
