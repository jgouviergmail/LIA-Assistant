"""One read of the person's mailbox: the rows made to say what the inbox holds now.

A read lists the inbox's ids since the start line (``inbox.read_inbox_ids``, no message read),
then, against the rows of THIS mailbox (``source``):

- a mail the rows do not know is read at the metadata level, the newest first, a bounded
  number per read (``MAIL_ANALYSIS_NEW_PER_SYNC``: the next read is then due at once, so a
  whole inbox is read in a few passes, never one poll at a time), and gets its row: due for
  its sort; set
  aside, wordless, when it is one of LIA's own e-mails (an SMS command e-mail, or one LIA
  sent from its own mailbox: ``shared/lia_own_mail``); ready with no analysis
  when it was answered already (``inbox.read_answers``: nothing left to decide about it);
  with the category a rule on its sender gives — a sender the person called noise is never
  sent to a model;
- a row whose mail is no longer found is marked left (hidden, never analysed, given back as it
  was when the mail comes back), and so is every row of the person's other mailboxes.

No session is held while the provider answers (ADR-304): the rows are read, then the mailbox,
then the rows written in one short transaction. The read is CLAIMED on the person's preferences
before the mailbox is opened (an owner token, a stale claim taken over), and its writes check,
under that row's lock, that the claim is still theirs: a read another run took over writes
nothing (ADR-263). A failure is said with its code on the person's preferences, and no row is
touched by a read that failed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Final
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import structlog

from src.core.config import settings
from src.core.constants import MAIL_ANALYSIS_CLAIM_STALE_MINUTES
from src.core.time_utils import resolve_user_timezone
from src.domains.connectors.act_refusals import (
    NOT_CONNECTED,
    PROVIDER_UNAVAILABLE,
    RECONNECT_REQUIRED,
    classify_provider_failure,
)
from src.domains.connectors.active_client import ClientUnavailable, open_active_client
from src.domains.mail_analysis.inbox import (
    InboxListingStalledError,
    InboxMail,
    InboxReader,
    read_answers,
    read_inbox_ids,
    read_new_mails,
)
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.domains.mail_analysis.privacy import MailHeader, seal_header, sender_digest
from src.domains.mail_analysis.repository import (
    MailAnalysisItemRepository,
    MailAnalysisSenderRuleRepository,
    NewRow,
)
from src.domains.mail_analysis.source import MAILBOX_CATEGORY, MailSource, opening, source_of
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailCategory
from src.domains.shared.lia_own_mail import lia_addresses_of
from src.domains.users.models import User
from src.domains.workbench.mail_query import compose_query
from src.domains.workbench.schemas.mail import SYSTEM_FOLDER_PREFIX, MailListing
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: The folder the analysis reads, as the Tools' listing names it.
_INBOX: Final = f"{SYSTEM_FOLDER_PREFIX}inbox"


@dataclass(frozen=True, slots=True)
class SyncOutcome:
    """What one read of the mailbox did.

    Attributes:
        read: New mails read at the metadata level (what the register files).
        added: Rows added (due, set aside, ready or ruled).
        answered: Of them, mails answered already: ready, never sent to a model.
        left: Rows of this mailbox marked left.
        returned: Rows given back, their mail found again.
        other_mailboxes: Rows of the person's other mailboxes marked left.
        unreadable: New mails whose read failed, left for the next read.
        complete: False when the bound cut the listing of the inbox.
        more_to_read: New mails were left for the next read by the bound of this one, which
            moved on: that read is due at once. A read that read nothing it tried leaves the
            next to the poll, so a mailbox failing on every mail is not read again and again.
    """

    read: int
    added: int
    answered: int
    left: int
    returned: int
    other_mailboxes: int
    unreadable: int
    complete: bool
    more_to_read: bool


@dataclass(frozen=True, slots=True)
class SyncRefused:
    """Why a read of the mailbox did not happen — also recorded on the person's preferences.

    Attributes:
        code: The providers' refusal code (``connectors.act_refusals``): no connector, a
            reconnection required, the provider unavailable…
    """

    code: str


class SyncClaimLost(Exception):
    """The read was taken over by another run while it listened: it writes nothing."""


def inbox_query(source: MailSource, since_on: date | None, zone: ZoneInfo) -> str:
    """The listing of the inbox since ``since_on``, in the clients' language."""
    listing = MailListing(folder=_INBOX, after=since_on)
    return compose_query(source.provider, listing, zone).query


async def reconcile(
    user_id: UUID,
    client: InboxReader,
    source: MailSource,
    *,
    token: UUID,
    since_on: date | None,
    zone: ZoneInfo,
    now: datetime,
) -> SyncOutcome:
    """Make the rows of ``source`` say what its inbox holds now (see the module).

    Args:
        user_id: The person.
        client: Their mailbox's open client.
        source: That mailbox.
        token: The claim this read holds on the person's preferences.
        since_on: The first day covered; None for the whole inbox (up to the bound).
        zone: The person's zone (where a day starts; every instant a state carries).
        now: The instant of this read.

    Returns:
        What the read did.

    Raises:
        InboxListingStalledError: The listing could not be trusted whole: nothing changed.
        SyncClaimLost: Another run took the read over: nothing changed.
        Exception: The provider's failure, as its client raised it: nothing changed.
    """
    listing = await read_inbox_ids(
        client, inbox_query(source, since_on, zone), limit=settings.mail_analysis_tracked_max
    )
    async with get_db_context() as db:
        known = await MailAnalysisItemRepository(db).known(user_id, source)

    present = set(listing.ids)
    unknown = [message_id for message_id in listing.ids if message_id not in known]
    returned = [message_id for message_id in present & known.keys() if known[message_id]]
    gone = [message_id for message_id in known.keys() - present if not known[message_id]]
    bound = settings.mail_analysis_new_per_sync
    # Which mailbox is LIA's own, on a short session closed before the provider answers.
    lia_addresses = await lia_addresses_of(user_id)
    read = await read_new_mails(client, unknown[:bound], now=now, lia_addresses=lia_addresses)
    answered = await read_answers(client, read.mails, zone=zone)
    more_to_read = len(unknown) > bound and bool(read.mails)

    async with get_db_context() as db:
        preferences = MailAnalysisPreferencesRepository(db)
        if not await preferences.holds_sync(user_id, token):
            raise SyncClaimLost
        items = MailAnalysisItemRepository(db)
        rules = await MailAnalysisSenderRuleRepository(db).categories_of(
            user_id, (sender_digest(user_id, mail.sender_address) for mail in read.mails)
        )
        rows = [_new_row(user_id, mail, rules, answered) for mail in read.mails]
        outcome = SyncOutcome(
            read=len(read.mails),
            added=await items.add(user_id, source, rows, now=now),
            answered=len(answered),
            left=await items.mark_left(user_id, source, gone, now=now),
            # A mail moved out while the inbox was listed is still in the listing: not
            # given back by it (the act's own word stands, `shared/inbox_moves`).
            returned=await items.bring_back(user_id, source, returned, now=now, left_by=now),
            other_mailboxes=await items.leave_other_mailboxes(user_id, source, now=now),
            unreadable=read.unreadable,
            complete=listing.complete,
            more_to_read=more_to_read,
        )
        await preferences.record_synced(user_id, token, now=now, more_to_read=more_to_read)
    return outcome


async def sync_inbox(
    user_id: UUID, *, now: datetime | None = None
) -> SyncOutcome | SyncRefused | None:
    """Read the person's mailbox once, if their analysis is on.

    Run under ``infrastructure/scheduler/mail_analysis_runs``, which tells the registers what
    the read opened; an inactive or deleted account's mailbox is never opened.

    Args:
        user_id: The person.
        now: The instant of this read (the clock's, by default).

    Returns:
        What the read did; why it could not be done (also recorded, as a code, on the
        person's preferences); None when nothing was tried — the analysis off, or another run
        holding the read.
    """
    moment = now or datetime.now(UTC)
    scope = await _scope_of(user_id)
    if scope is None:
        return None
    token = uuid4()
    stale_before = moment - timedelta(minutes=MAIL_ANALYSIS_CLAIM_STALE_MINUTES)
    async with get_db_context() as db:
        claimed = await MailAnalysisPreferencesRepository(db).claim_sync(
            user_id, token=token, now=moment, stale_before=stale_before
        )
    if not claimed:
        return None
    try:
        return await _read_claimed(user_id, token, scope, moment)
    except SyncClaimLost:
        return None


@dataclass(frozen=True, slots=True)
class _Scope:
    """What a read of the person's mailbox covers: since when, on which wall."""

    since_on: date | None
    zone: ZoneInfo


async def _scope_of(user_id: UUID) -> _Scope | None:
    """What a read covers, or None when it must not happen (off, inactive, deleted)."""
    async with get_db_context() as db:
        preferences = await MailAnalysisPreferencesRepository(db).of(user_id)
        person = await db.get(User, user_id)
    if preferences is None or not preferences.enabled or person is None:
        return None
    if not person.is_active or person.deleted_at is not None:
        return None
    since_on = None if preferences.whole_inbox else preferences.since_on
    return _Scope(since_on=since_on, zone=resolve_user_timezone(person))


async def _read_claimed(
    user_id: UUID, token: UUID, scope: _Scope, now: datetime
) -> SyncOutcome | SyncRefused:
    """The read this run claimed: the mailbox opened, its rows reconciled, or why not.

    Opening the mailbox is part of the read: a grant revoked at the door is named by
    ``opening``, and any other failure there (the token endpoint out of reach) is classified
    like a failure of the read itself, its claim given back.
    """
    provider: str | None = None
    try:
        async with opening(open_active_client(MAILBOX_CATEGORY, user_id)) as opened:
            if isinstance(opened, ClientUnavailable):
                unconnected = opened is ClientUnavailable.NO_CONNECTOR
                code = NOT_CONNECTED if unconnected else RECONNECT_REQUIRED
            else:
                provider = opened.connector_type.value
                return await reconcile(
                    user_id,
                    opened.client,
                    source_of(opened),
                    token=token,
                    since_on=scope.since_on,
                    zone=scope.zone,
                    now=now,
                )
    except SyncClaimLost:
        raise  # another run holds the read: it says nothing on the preferences
    except InboxListingStalledError:
        code = PROVIDER_UNAVAILABLE
    except Exception as error:  # noqa: BLE001 — classified by its type, never its words
        code, _facts = classify_provider_failure(error, act=False)
        logger.warning(
            "mail_analysis_sync_failed",
            code=code,
            provider=provider,
            error_type=type(error).__name__,
        )
    return await _refused(user_id, token, code, now)


async def _refused(user_id: UUID, token: UUID, code: str, now: datetime) -> SyncRefused:
    """Record why a read of the mailbox did not happen, its claim given back; no row touched."""
    async with get_db_context() as db:
        await MailAnalysisPreferencesRepository(db).record_sync_failed(
            user_id, token, code, now=now
        )
    return SyncRefused(code=code)


def _new_row(
    user_id: UUID,
    mail: InboxMail,
    rules: Mapping[str, MailCategory],
    answered: Mapping[str, datetime],
) -> NewRow:
    """The row a new mail starts with (see the module)."""
    digest = sender_digest(user_id, mail.sender_address)
    if mail.lia_traffic:
        return NewRow(
            message_id=mail.message_id,
            thread_id=mail.thread_id,
            received_at=mail.received_at,
            sender_digest=digest,
            header_encrypted=None,
            status=MailAnalysisStatus.SET_ASIDE,
            person_category=None,
            answered_at=None,
        )
    ruled = rules.get(digest)
    answered_at = answered.get(mail.message_id)
    due = answered_at is None and ruled is not MailCategory.NOISE
    return NewRow(
        message_id=mail.message_id,
        thread_id=mail.thread_id,
        received_at=mail.received_at,
        sender_digest=digest,
        header_encrypted=seal_header(
            MailHeader(
                sender_name=mail.sender_name,
                sender_address=mail.sender_address,
                subject=mail.subject,
            )
        ),
        status=MailAnalysisStatus.PENDING if due else MailAnalysisStatus.READY,
        person_category=ruled,
        answered_at=answered_at,
    )


__all__ = [
    "SyncClaimLost",
    "SyncOutcome",
    "SyncRefused",
    "inbox_query",
    "reconcile",
    "sync_inbox",
]
