"""The person's explicit activation of SMS sending, its code, and where the commands go (§ 5.2).

Activation needs, read live: the operator's switches, an active mail connector that states its
own address. It mints the code once (``shared/sms_command_mail.mint_code``), keeps it encrypted
and remembers where commands come from and go, as an owner-keyed digest: the Shortcut checks
the sender and listens on the destination, so a change of either stops every send until the
person confirms the Shortcut follows. The code is revealed to the person's session alone and
never logged, exported or shown to a model.

The commands go to the mailbox's own address unless the person chose another their iPhone
receives at once (an address its Mail is pushed, say). Such an address is proven theirs first:
a short code the mailbox e-mails to it, typed back here — bounded in time, in wrong attempts and
in how often another one leaves (amendment 2026-11-19). Neither address nor code is logged.
"""

from __future__ import annotations

import hmac
import math
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS
from src.core.exceptions import (
    AuthorizationError,
    ResourceConflictError,
    raise_structured_validation_error,
)
from src.core.i18n import resolve_language
from src.core.i18n_sms import SMS_DESTINATION_CODE_BODY, SMS_DESTINATION_CODE_SUBJECT
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.validators import validate_email
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.ingestion.authority import lock_active_owner
from src.domains.ingestion.key_material import initialize_owner_key, key_for_owner
from src.domains.shared.sms_command_mail import mint_code
from src.domains.sms.preferences import SmsPreferences
from src.domains.sms.search import blind_digest
from src.domains.sms.sending_models import SmsSendingSettings
from src.domains.sms.sending_schemas import (
    SmsSendingCode,
    SmsSendingStatus,
)
from src.domains.sms.sending_transport import (
    Mailbox,
    open_mailbox,
    require_ready,
    send_destination_code,
)
from src.domains.sms.sent_counts import sent_outcomes
from src.domains.telephony.phone_numbers import deployment_region
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

#: What a typed code did to the change in flight.
_Verdict = Literal["proven", "wrong", "expired"]


async def read_mailbox(owner: UUID) -> Mailbox:
    """The active mail connector, read live: whether it can send, and the address it states.

    Network; no session held. The returned mailbox carries no client: it is a reading.
    """
    async with open_mailbox(owner) as mailbox:
        return Mailbox(mailbox.readiness, mailbox.provider, mailbox.address)


def chosen_destination(row: SmsSendingSettings | None) -> str | None:
    """The address the person proved theirs for the commands, when they chose one."""
    if row is None or not row.destination_encrypted:
        return None
    return decrypt_data(row.destination_encrypted)


def destination_digest(owner: User, sender: str, destination: str) -> str:
    """The owner-keyed digest of where commands come from and go (never the addresses)."""
    route = f"{sender.casefold()}\n{destination.casefold()}"
    return blind_digest(owner.id, "sms_destination", route, key=key_for_owner(owner))


def _code_digest(owner: User, code: str, address: str) -> str:
    """The owner-keyed digest of a proving code, bound to the address it proves."""
    bound = f"{code}\n{address.casefold()}"
    return blind_digest(owner.id, "sms_destination_code", bound, key=key_for_owner(owner))


def _pending(row: SmsSendingSettings | None, now: datetime) -> tuple[str | None, datetime | None]:
    """The address being proven and until when its code is valid; nothing once it expired."""
    if row is None or row.pending_destination_encrypted is None or row.pending_sent_at is None:
        return None, None
    until = row.pending_sent_at + timedelta(seconds=settings.sms_destination_code_ttl_seconds)
    if until <= now:
        return None, None
    return decrypt_data(row.pending_destination_encrypted), until


def _clear_pending(row: SmsSendingSettings) -> None:
    """No change in flight any more."""
    row.pending_destination_encrypted = None
    row.pending_code_digest = None
    row.pending_sent_at = None
    row.pending_attempts = 0


def _route_changed(
    row: SmsSendingSettings | None, user: User | None, sender: str | None, destination: str | None
) -> bool:
    """Whether where commands come from or go differs from what the person last confirmed."""
    if row is None or not row.enabled or sender is None or destination is None:
        return False
    if user is None or user.ingestion_key_encrypted is None:
        return False
    return row.destination_digest != destination_digest(user, sender, destination)


async def sending_row(db: AsyncSession, owner: UUID) -> SmsSendingSettings | None:
    """The account's sending settings, when it ever activated sending or chose an address."""
    found = await db.scalars(
        select(SmsSendingSettings)
        .where(SmsSendingSettings.user_id == owner)
        .execution_options(populate_existing=True)
    )
    return found.one_or_none()


async def read_sending_status(owner: UUID) -> SmsSendingStatus:
    """The sending fold, read live: switches, mailbox, destination, activation, the last day."""
    mailbox = await read_mailbox(owner)
    offered = await is_capability_enabled(PlatformCapability.SMS) and await is_capability_enabled(
        PlatformCapability.SMS_SENDING
    )
    async with get_db_context() as db:
        user = await db.get(User, owner)
        row = await sending_row(db, owner)
        destination = chosen_destination(row) or mailbox.address
        changed = _route_changed(row, user, mailbox.address, destination)
        pending, until = _pending(row, datetime.now(UTC))
        sent, failed, uncertain = await _last_day(db, owner)
    return SmsSendingStatus(
        offered=offered,
        enabled=bool(row is not None and row.enabled),
        assistant_reads=bool(
            user is not None and SmsPreferences.from_stored(user.sms_preferences).assistant_enabled
        ),
        connector=mailbox.readiness,
        provider=mailbox.provider,
        address=mailbox.address,
        destination=destination,
        destination_custom=bool(row is not None and row.destination_encrypted),
        destination_pending=pending,
        destination_pending_until=until,
        destination_code_length=settings.sms_destination_code_length,
        destination_changed=changed,
        has_code=bool(row is not None and row.code_encrypted),
        sent_today=sent,
        failed_today=failed,
        uncertain_today=uncertain,
        region=deployment_region(),
        max_recipients=settings.sms_send_max_recipients,
        max_body_chars=settings.sms_send_max_body_chars,
        recipient_query_min_chars=EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS,
    )


async def _last_day(db: AsyncSession, owner: UUID) -> tuple[int, int, int]:
    """Hand-offs of the last 24 hours: all, certainly not handed over, possibly left.

    Counted as the page reads each one, by the one count the statistics read too
    (``sent_counts.sent_outcomes``), so a crash's leftovers count where they are shown.
    """
    now = datetime.now(UTC)
    day = await sent_outcomes(db, owner, now=now, since=now - timedelta(hours=24))
    return day.total, day.failed, day.unknown


async def _ready_address(owner: UUID) -> str:
    """The address a ready mailbox states, or why sending cannot be set up (``require_ready``)."""
    return require_ready(await read_mailbox(owner))


async def activate_sending(owner: UUID) -> SmsSendingStatus:
    """Turn sending on: the code minted once, where commands come from and go remembered.

    Raises:
        ResourceConflictError: No active mail connector, or one stating no address.
        AuthorizationError: SMS or SMS sending is switched off.
    """
    sender = await _ready_address(owner)
    async with get_db_context() as db:
        user = await lock_active_owner(db, owner)
        await require_capability_fresh(db, PlatformCapability.SMS)
        await require_capability_fresh(db, PlatformCapability.SMS_SENDING)
        await initialize_owner_key(db, user)
        row = await sending_row(db, owner)
        if row is None:
            row = SmsSendingSettings(user_id=owner)
            db.add(row)
        if not row.code_encrypted:
            row.code_encrypted = encrypt_data(mint_code())
            row.code_rotated_at = datetime.now(UTC)
        row.enabled = True
        row.destination_digest = destination_digest(user, sender, chosen_destination(row) or sender)
    return await read_sending_status(owner)


async def deactivate_sending(owner: UUID) -> SmsSendingStatus:
    """Turn sending off at once; the code is kept for a later activation.

    Raises:
        AuthenticationError: The account is no longer active.
    """
    async with get_db_context() as db:
        await lock_active_owner(db, owner)
        row = await sending_row(db, owner)
        if row is not None:
            row.enabled = False
    return await read_sending_status(owner)


async def confirm_destination(owner: UUID) -> SmsSendingStatus:
    """The person says their Shortcut follows where commands now come from and go.

    Raises:
        ResourceConflictError: No active mail connector, or one stating no address.
        AuthorizationError: Sending is not activated.
    """
    sender = await _ready_address(owner)
    async with get_db_context() as db:
        user = await lock_active_owner(db, owner)
        row = await sending_row(db, owner)
        if row is None or not row.enabled:
            raise AuthorizationError(detail={"error_code": "SMS_SENDING_DISABLED"})
        await initialize_owner_key(db, user)
        row.destination_digest = destination_digest(user, sender, chosen_destination(row) or sender)
    return await read_sending_status(owner)


async def request_destination(owner: UUID, address: str) -> SmsSendingStatus:
    """Send the commands to another address of the person's, once it is proven theirs.

    The mailbox's own address needs no proof: typing it takes a chosen one back at once. Any
    other is e-mailed a code from the mailbox — the change claimed and committed before the
    e-mail leaves — and serves only once the code is typed back (``verify_destination``) and
    the person confirms their Shortcut follows.

    Args:
        owner: Whose commands.
        address: The address typed.

    Returns:
        The fold as it now reads: the change in flight, or the mailbox's own address back.

    Raises:
        StructuredValidationError: Not one e-mail address (``sms_destination_invalid``); the
            refusal never quotes what was typed.
        ResourceConflictError: No ready mailbox; another code left too recently
            (``SMS_DESTINATION_CODE_TOO_SOON``, with ``retry_after``); the code certainly
            never left (``SMS_DESTINATION_MAIL_FAILED``).
        AuthorizationError: SMS or SMS sending is switched off.
    """
    typed = address.strip()
    if not validate_email(typed):
        raise_structured_validation_error(
            "sms_destination_invalid",
            ["body", "address"],
            "This is not one e-mail address.",
            None,
            {},
        )
    async with open_mailbox(owner) as mailbox:
        sender = require_ready(mailbox)
        if typed.casefold() == sender.casefold():
            await _forget_destination(owner)
        else:
            await _prove(owner, mailbox, typed)
    return await read_sending_status(owner)


async def _prove(owner: UUID, mailbox: Mailbox, address: str) -> None:
    """Claim a code for ``address`` (committed first), then e-mail it once from the mailbox."""
    length = settings.sms_destination_code_length
    code = f"{secrets.randbelow(10**length):0{length}d}"
    digest = await _claim_code(owner, address, code)
    language = resolve_language()
    minutes = math.ceil(settings.sms_destination_code_ttl_seconds / 60)
    sent = await send_destination_code(
        mailbox,
        address,
        SMS_DESTINATION_CODE_SUBJECT[language],
        SMS_DESTINATION_CODE_BODY[language].format(code=code, minutes=minutes),
    )
    if sent.state == "failed":
        # Certainly never handed over: nothing waits, and the person may ask again at once. A
        # lost answer keeps the change: the code may have arrived.
        await _drop_pending(owner, digest)
        raise ResourceConflictError(
            "sms_sending", detail={"error_code": "SMS_DESTINATION_MAIL_FAILED"}
        )


async def _claim_code(owner: UUID, address: str, code: str) -> str:
    """Under the owner lock: switches on, the resend bound kept, the change in flight recorded.

    Returns:
        The code's digest, which names this change to whoever settles it.
    """
    now = datetime.now(UTC)
    async with get_db_context() as db:
        user = await lock_active_owner(db, owner)
        await require_capability_fresh(db, PlatformCapability.SMS)
        await require_capability_fresh(db, PlatformCapability.SMS_SENDING)
        await initialize_owner_key(db, user)
        row = await sending_row(db, owner)
        if row is None:
            row = SmsSendingSettings(user_id=owner)
            db.add(row)
        wait = _resend_wait(row, now)
        if wait > 0:
            raise ResourceConflictError(
                "sms_sending",
                detail={"error_code": "SMS_DESTINATION_CODE_TOO_SOON", "retry_after": wait},
            )
        digest = _code_digest(user, code, address)
        row.pending_destination_encrypted = encrypt_data(address)
        row.pending_code_digest = digest
        row.pending_sent_at = now
        row.pending_attempts = 0
    return digest


def _resend_wait(row: SmsSendingSettings, now: datetime) -> int:
    """Whole seconds before another code may leave; 0 when it may."""
    if row.pending_sent_at is None:
        return 0
    bound = row.pending_sent_at + timedelta(seconds=settings.sms_destination_resend_seconds)
    return max(0, math.ceil((bound - now).total_seconds()))


async def _drop_pending(owner: UUID, digest: str) -> None:
    """Forget a change whose code certainly never left, unless a newer one replaced it."""
    async with get_db_context() as db:
        await lock_active_owner(db, owner)
        row = await sending_row(db, owner)
        if row is not None and row.pending_code_digest == digest:
            _clear_pending(row)


async def verify_destination(owner: UUID, code: str) -> SmsSendingStatus:
    """The code typed back: the address it proves now receives the commands.

    Every wrong code counts; the last one allowed voids the change, as does the code's expiry.
    The address serves once the person confirms their Shortcut follows (``confirm_destination``).

    Raises:
        ResourceConflictError: ``SMS_DESTINATION_CODE_WRONG``, or ``SMS_DESTINATION_CODE_EXPIRED``
            when no change is in flight any more (expired, voided, or never asked).
        AuthorizationError: SMS or SMS sending is switched off.
    """
    typed = "".join(code.split())
    async with get_db_context() as db:
        user = await lock_active_owner(db, owner)
        await require_capability_fresh(db, PlatformCapability.SMS)
        await require_capability_fresh(db, PlatformCapability.SMS_SENDING)
        row = await sending_row(db, owner)
        verdict = _judge(row, user, typed, datetime.now(UTC))
    # Raised once the verdict is committed: a wrong code stays counted.
    if verdict == "wrong":
        raise ResourceConflictError(
            "sms_sending", detail={"error_code": "SMS_DESTINATION_CODE_WRONG"}
        )
    if verdict == "expired":
        raise ResourceConflictError(
            "sms_sending", detail={"error_code": "SMS_DESTINATION_CODE_EXPIRED"}
        )
    return await read_sending_status(owner)


def _judge(row: SmsSendingSettings | None, user: User, code: str, now: datetime) -> _Verdict:
    """Settle a typed code against the change in flight, recording what it did to it."""
    pending, _ = _pending(row, now)
    if row is None or pending is None or row.pending_code_digest is None:
        if row is not None:
            _clear_pending(row)
        return "expired"
    if hmac.compare_digest(row.pending_code_digest, _code_digest(user, code, pending)):
        row.destination_encrypted = row.pending_destination_encrypted
        _clear_pending(row)
        return "proven"
    row.pending_attempts += 1
    if row.pending_attempts >= settings.sms_destination_max_attempts:
        _clear_pending(row)
        return "expired"
    return "wrong"


async def cancel_destination_change(owner: UUID) -> SmsSendingStatus:
    """Call off the change in flight; an address already proven keeps receiving the commands.

    Raises:
        AuthenticationError: The account is no longer active.
    """
    async with get_db_context() as db:
        await lock_active_owner(db, owner)
        row = await sending_row(db, owner)
        if row is not None:
            _clear_pending(row)
    return await read_sending_status(owner)


async def reset_destination(owner: UUID) -> SmsSendingStatus:
    """Back to the mailbox's own address; a change in flight is called off too.

    Raises:
        AuthenticationError: The account is no longer active.
    """
    await _forget_destination(owner)
    return await read_sending_status(owner)


async def _forget_destination(owner: UUID) -> None:
    """No chosen address, no change in flight: the commands go to the mailbox's own address."""
    async with get_db_context() as db:
        await lock_active_owner(db, owner)
        row = await sending_row(db, owner)
        if row is not None:
            row.destination_encrypted = None
            _clear_pending(row)


async def reveal_code(owner: UUID) -> SmsSendingCode:
    """The code, to the person's own session (``no-store`` at the route).

    Raises:
        AuthorizationError: Sending was never activated.
    """
    async with get_db_context() as db:
        row = await sending_row(db, owner)
        if row is None or not row.code_encrypted:
            raise AuthorizationError(detail={"error_code": "SMS_SENDING_DISABLED"})
        return SmsSendingCode(code=decrypt_data(row.code_encrypted))


async def regenerate_code(owner: UUID) -> SmsSendingCode:
    """A new code at once; e-mails carrying the old one are no longer obeyed by the iPhone.

    Raises:
        AuthorizationError: Sending was never activated.
    """
    code = mint_code()
    async with get_db_context() as db:
        await lock_active_owner(db, owner)
        row = await sending_row(db, owner)
        if row is None or not row.code_encrypted:
            raise AuthorizationError(detail={"error_code": "SMS_SENDING_DISABLED"})
        row.code_encrypted = encrypt_data(code)
        row.code_rotated_at = datetime.now(UTC)
    return SmsSendingCode(code=code)
