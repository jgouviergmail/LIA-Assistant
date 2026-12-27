"""Connecting LIA's own mailbox: which account may be, and how it is stored (spec 2026-12-23).

LIA moves to the trash whatever, in its mailbox, the person did not write. Connecting the
wrong Google account would therefore empty somebody's real inbox, so a connection is
JUDGED before anything is stored (:func:`judge_connection`, pure), on facts read in two
moments that never overlap:

1. what the provider says, read with no database session open (ADR-304): the mailbox's
   own address, size, history position and instance marker, on the tokens the callback
   just received (:func:`observe_mailbox`); and what the person's own Gmail treats as
   theirs, through their own connector (:func:`read_owner_gmail`);
2. what LIA stores, read and written in ONE transaction under the activation locks
   (:func:`activate_lia_mailbox`): the account's verified address, the provider accounts
   already linked, and — for a reconnection — the Google account the mailbox was
   connected with.

The mailbox has a grant of its own (it is another Google account) and its history
position is taken AT ACTIVATION: nothing that was in the mailbox before it was connected
is ever read, judged or moved. A reconnection of the same account keeps that position,
so what arrived while the grant was expired is read.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Final
from urllib.parse import urlsplit
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import OAUTH_TOKEN_DEFAULT_LIFETIME_SECONDS
from src.core.field_names import FIELD_LIA_MAILBOX_IDENTITY_CHECK, FIELD_OAUTH_ACCOUNT_EMAIL
from src.core.oauth.flow_handler import OAuthTokenResponse
from src.core.security import encrypt_data
from src.domains.connectors.active_client import ClientUnavailable, open_client_by_type
from src.domains.connectors.clients.google_gmail_settings_client import (
    GoogleGmailSettingsClient,
)
from src.domains.connectors.clients.google_lia_mailbox_client import GoogleLiaMailboxClient
from src.domains.connectors.lia_mailbox_anchor import MailboxAnchor, anchor_metadata, anchor_of
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType, OAuthGrant
from src.domains.connectors.oauth_bulk import scopes_cover_connector
from src.domains.connectors.oauth_identity import ProviderIdentity
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.service import ConnectorService
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.users.verified_address import verified_address_of
from src.infrastructure.email.mailbox_identity import same_mailbox

logger = structlog.get_logger(__name__)

_PROVIDER: Final = "google"
_MAILBOX: Final = ConnectorType.GOOGLE_LIA_MAILBOX
#: The Gmail label an instance writes in the mailbox it sweeps; what follows the prefix
#: names the instance. Two instances sweeping one mailbox would both answer every mail.
INSTANCE_LABEL_PREFIX: Final = "lia-instance/"
#: What the check of the person's own Gmail, stored with the connector, says.
IDENTITY_CHECK_CLEAR: Final = "clear"
IDENTITY_CHECK_UNKNOWN: Final = "unknown"
#: The statuses in which the person sees a mailbox connected: authorising it again is a
#: reconnection, which must name the same Google account.
_HELD_TO_ITS_ACCOUNT: Final = frozenset({ConnectorStatus.ACTIVE, ConnectorStatus.ERROR})


class ConnectionRefusal(StrEnum):
    """Why a Google account may not be LIA's mailbox; the value is what the page reads."""

    OWNER_ADDRESS_UNVERIFIED = "owner_address_unverified"
    SAME_ACCOUNT = "same_account"
    ALREADY_CONNECTED_MAILBOX = "already_connected_mailbox"
    OWNER_SENDING_IDENTITY = "owner_sending_identity"
    EXISTING_MAIL_UNACKNOWLEDGED = "existing_mail_unacknowledged"
    SCOPES_DENIED = "scopes_denied"
    ACCOUNT_MISMATCH = "account_mismatch"
    IN_USE_BY_ANOTHER_INSTANCE = "in_use_by_another_instance"


class ConnectionRefused(Exception):
    """The account authorised may not be LIA's mailbox.

    Attributes:
        refusal: The reason, a bounded code — never an address.
    """

    def __init__(self, refusal: ConnectionRefusal) -> None:
        super().__init__(refusal.value)
        self.refusal = refusal


@dataclass(frozen=True, slots=True)
class LinkedAccount:
    """A provider account the person already linked for their own services."""

    subject: str
    email: str | None


@dataclass(frozen=True, slots=True)
class OwnerGmail:
    """What the person's own Gmail says is theirs.

    Attributes:
        primary: The mailbox's own address.
        aliases: The other addresses Gmail TREATS AS THE PERSON'S. A message from one
            of them is filed as sent by the person, and a reply to it is addressed to
            its recipients rather than to its sender: LIA's address among them breaks
            both directions of the exchange.
    """

    primary: str | None
    aliases: frozenset[str]


@dataclass(frozen=True, slots=True)
class ConnectionFacts:
    """Everything a connection is judged on.

    Attributes:
        owner_email: The account's e-mail address.
        owner_verified: Whether that address is verified.
        mailbox_address: The address of the Google account authorised, as its own
            mailbox states it.
        account_subject: That account's stable Google subject.
        own_accounts: The provider accounts the person linked for their own services.
        owner_gmail: What the person's own Gmail says is theirs; None when it could not
            be read (no Gmail of theirs, or a read that failed) — unknown, never « none ».
        messages_total: How many messages the mailbox already holds.
        acknowledged: Whether the person confirmed connecting a mailbox already in use.
        new_mailbox_max: Past this many messages, the confirmation is asked.
        known_subject: The Google account the mailbox is already connected with, for a
            reconnection; None for a first connection.
        other_instance_marker: Whether the mailbox carries another LIA instance's label.
    """

    owner_email: str
    owner_verified: bool
    mailbox_address: str
    account_subject: str
    own_accounts: tuple[LinkedAccount, ...]
    owner_gmail: OwnerGmail | None
    messages_total: int
    acknowledged: bool
    new_mailbox_max: int
    known_subject: str | None
    other_instance_marker: bool


def _is_the_persons_own(facts: ConnectionFacts) -> bool:
    """Whether the mailbox is one the person already uses as theirs."""
    if any(
        account.subject == facts.account_subject
        or same_mailbox(account.email, facts.mailbox_address)
        for account in facts.own_accounts
    ):
        return True
    gmail = facts.owner_gmail
    return gmail is not None and same_mailbox(gmail.primary, facts.mailbox_address)


def judge_connection(facts: ConnectionFacts) -> ConnectionRefusal | None:
    """Whether the account authorised may be LIA's mailbox.

    Args:
        facts: What the provider says and what LIA stores.

    Returns:
        The first reason to refuse, or None when the mailbox may be connected.
    """
    if not facts.owner_verified:
        return ConnectionRefusal.OWNER_ADDRESS_UNVERIFIED
    if facts.known_subject is not None and facts.account_subject != facts.known_subject:
        return ConnectionRefusal.ACCOUNT_MISMATCH
    if same_mailbox(facts.mailbox_address, facts.owner_email):
        return ConnectionRefusal.SAME_ACCOUNT
    if _is_the_persons_own(facts):
        return ConnectionRefusal.ALREADY_CONNECTED_MAILBOX
    gmail = facts.owner_gmail
    if gmail is not None and any(
        same_mailbox(alias, facts.mailbox_address) for alias in gmail.aliases
    ):
        return ConnectionRefusal.OWNER_SENDING_IDENTITY
    if facts.other_instance_marker:
        return ConnectionRefusal.IN_USE_BY_ANOTHER_INSTANCE
    asked = facts.known_subject is None and facts.messages_total > facts.new_mailbox_max
    if asked and not facts.acknowledged:
        return ConnectionRefusal.EXISTING_MAIL_UNACKNOWLEDGED
    return None


# --- what the provider says ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MailboxObservation:
    """What the mailbox itself states, read on the tokens just received.

    Attributes:
        address: Its own address.
        messages_total: How many messages it holds.
        history_id: Its history position now: where a first connection starts reading.
        other_instance_marker: Whether it carries another LIA instance's label.
        has_own_marker: Whether it already carries this instance's label.
    """

    address: str
    messages_total: int
    history_id: str
    other_instance_marker: bool
    has_own_marker: bool


def instance_label() -> str:
    """The Gmail label naming THIS instance in the mailbox it sweeps."""
    return f"{INSTANCE_LABEL_PREFIX}{urlsplit(settings.api_url).netloc or settings.api_url}"


def _credentials_of(tokens: OAuthTokenResponse) -> ConnectorCredentials:
    """The callback's tokens as connector credentials.

    Raises:
        ValueError: The provider issued no offline credentials.
    """
    if not tokens.refresh_token or not tokens.access_token:
        raise ValueError("Provider did not issue offline credentials")
    lifetime = tokens.expires_in or OAUTH_TOKEN_DEFAULT_LIFETIME_SECONDS
    return ConnectorCredentials(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        expires_at=datetime.now(UTC) + timedelta(seconds=lifetime),
    )


def _markers(labels: Mapping[str, str]) -> tuple[bool, bool]:
    """Whether the labels name another instance, and whether they name this one."""
    own = instance_label().casefold()
    names = {
        name.casefold()
        for name in labels.values()
        if name.casefold().startswith(INSTANCE_LABEL_PREFIX)
    }
    return bool(names - {own}), own in names


async def observe_mailbox(user_id: UUID, tokens: OAuthTokenResponse) -> MailboxObservation:
    """Read what the mailbox states of itself. Holds no database session.

    Two provider calls, at a connection only: the profile (address, size, history
    position) and the labels, read past any cache — a kept list would hide another
    instance's marker, and nothing of a mailbox not yet connected is to be cached.

    Args:
        user_id: The account connecting it.
        tokens: The tokens the callback just received.

    Returns:
        The mailbox's address, size, history position and instance markers.

    Raises:
        ValueError: The tokens are not offline credentials, or the mailbox states no
            address or no history position.
    """
    client = GoogleLiaMailboxClient(user_id, _credentials_of(tokens), DetachedConnectorService())
    try:
        profile = await client.get_profile()
        labels = await client.list_labels(use_cache=False)
    finally:
        await client.close()
    address = str(profile.get("emailAddress") or "")
    history_id = str(profile.get("historyId") or "")
    if not address or not history_id:
        raise ValueError("The mailbox did not state its address and history position")
    other, own = _markers(labels)
    return MailboxObservation(
        address=address,
        messages_total=int(profile.get("messagesTotal") or 0),
        history_id=history_id,
        other_instance_marker=other,
        has_own_marker=own,
    )


def owner_gmail_of(answer: Mapping[str, Any]) -> OwnerGmail:
    """Read what a Gmail treats as its person's from its « send mail as » settings.

    Args:
        answer: The answer of ``users.settings.sendAs.list``.

    Returns:
        The primary address, and the others Gmail treats as an alias of it. An address
        the person merely sends on behalf of is left out: Gmail answers it at its own
        address, which is what LIA's must stay.
    """
    primary: str | None = None
    aliases: set[str] = set()
    for identity in answer.get("sendAs") or []:
        address = identity.get("sendAsEmail")
        if not address:
            continue
        if identity.get("isPrimary"):
            primary = str(address)
        elif identity.get("treatAsAlias"):
            aliases.add(str(address))
    return OwnerGmail(primary=primary, aliases=frozenset(aliases))


async def read_owner_gmail(user_id: UUID) -> OwnerGmail | None:
    """What the person's own Gmail says is theirs, when it can be read.

    One provider call, at a connection only, through the person's own Gmail connector
    — never through LIA's. Holds no database session while Gmail answers.

    Args:
        user_id: The account.

    Returns:
        The person's Gmail, or None when they connected none, or the read failed —
        unknown, never « nothing of theirs ».
    """
    try:
        async with open_client_by_type(ConnectorType.GOOGLE_GMAIL, user_id) as opened:
            if isinstance(opened, ClientUnavailable):
                return None
            settings_client = GoogleGmailSettingsClient(
                user_id, opened.client.credentials, DetachedConnectorService()
            )
            try:
                answer = await settings_client.list_send_as()
            finally:
                await settings_client.close()
    except Exception as error:  # noqa: BLE001 — an unread setting is « unknown », and said so
        logger.warning(
            "lia_mailbox_owner_gmail_unread", user_id=str(user_id), error_type=type(error).__name__
        )
        return None
    return owner_gmail_of(answer)


async def mark_instance(user_id: UUID) -> bool:
    """Write this instance's label in the mailbox, once its connection is stored.

    Through the stored connector, so the write runs under the mailbox's own cache
    identity. Best effort: the connection stands without it — only the guard against a
    second instance loses its witness, and that is logged.

    Args:
        user_id: The account.

    Returns:
        True when the label is there.
    """
    try:
        async with open_client_by_type(_MAILBOX, user_id) as opened:
            if isinstance(opened, ClientUnavailable):
                logger.warning(
                    "lia_mailbox_instance_label_unwritten",
                    user_id=str(user_id),
                    reason=opened.value,
                )
                return False
            await opened.client.get_or_create_label(instance_label())
    except Exception as error:  # noqa: BLE001 — a missing witness never undoes a connection
        logger.warning(
            "lia_mailbox_instance_label_unwritten",
            user_id=str(user_id),
            reason=type(error).__name__,
        )
        return False
    return True


# --- what LIA stores -----------------------------------------------------------------


async def reconnection_address(db: AsyncSession, user_id: UUID) -> str | None:
    """The address a new authorization must name, when it is a reconnection.

    Args:
        db: The caller's session.
        user_id: The account.

    Returns:
        The mailbox's address while the person sees it connected (active, or in error
        and waiting to be reconnected); None for a first connection — Google is then
        asked which account.
    """
    address: str | None = await db.scalar(
        select(OAuthGrant.email)
        .join(Connector, Connector.oauth_grant_id == OAuthGrant.id)
        .where(
            Connector.user_id == user_id,
            Connector.connector_type == _MAILBOX,
            Connector.status.in_(_HELD_TO_ITS_ACCOUNT),
        )
    )
    return address


async def activate_lia_mailbox(
    db: AsyncSession,
    user_id: UUID,
    account: ProviderIdentity,
    tokens: OAuthTokenResponse,
    client_id: str,
    *,
    observation: MailboxObservation,
    owner_gmail: OwnerGmail | None,
    acknowledged: bool,
) -> Connector:
    """Judge the connection under the activation locks, then store it; commits once.

    Args:
        db: The session; its transaction is committed here, on success only.
        user_id: The account connecting the mailbox.
        account: The verified identity of the Google account authorised.
        tokens: The tokens the callback received.
        client_id: The OAuth client the grant belongs to.
        observation: What the mailbox states of itself.
        owner_gmail: What the person's own Gmail says is theirs, None when unknown.
        acknowledged: Whether the person confirmed connecting a mailbox already in use.

    Returns:
        The connector, active.

    Raises:
        ConnectionRefused: The account may not be LIA's mailbox.
        ValueError: The provider issued no offline credentials or disclosed no scope.
    """
    credentials = _credentials_of(tokens)
    if not tokens.scope:
        raise ValueError("Provider did not disclose granted scopes")
    granted = set(tokens.scope.split())
    if not scopes_cover_connector(_MAILBOX, granted):
        raise ConnectionRefused(ConnectionRefusal.SCOPES_DENIED)

    # Lock order: owner and configuration, then the grant, then the connector row —
    # the order a token refresh and a grouped activation take (ADR-302).
    await ConnectorService(db)._lock_activation(user_id, (_MAILBOX,))
    grant = await db.scalar(
        select(OAuthGrant)
        .where(
            OAuthGrant.user_id == user_id,
            OAuthGrant.provider == _PROVIDER,
            OAuthGrant.client_id == client_id,
            OAuthGrant.subject == account.subject,
        )
        .with_for_update()
    )
    existing = await db.scalar(
        select(Connector)
        .where(Connector.user_id == user_id, Connector.connector_type == _MAILBOX)
        .with_for_update()
    )
    facts = await _stored_facts(
        db,
        user_id,
        account,
        existing,
        observation=observation,
        owner_gmail=owner_gmail,
        acknowledged=acknowledged,
    )
    refusal = judge_connection(facts)
    if refusal is not None:
        raise ConnectionRefused(refusal)

    encrypted = encrypt_data(credentials.model_dump_json())
    if grant is None:
        grant = OAuthGrant(
            user_id=user_id,
            provider=_PROVIDER,
            client_id=client_id,
            subject=account.subject,
            email=observation.address,
            scopes=sorted(granted),
            credentials_encrypted=encrypted,
        )
        db.add(grant)
        await db.flush()
    else:
        grant.email = observation.address
        grant.scopes = sorted(granted)
        grant.credentials_encrypted = encrypted

    reconnection = facts.known_subject is not None
    connector = existing or Connector(user_id=user_id, connector_type=_MAILBOX)
    if existing is None:
        db.add(connector)
    former_grant_id = connector.oauth_grant_id
    connector.oauth_grant_id = grant.id
    if former_grant_id is not None and former_grant_id != grant.id:
        # The mailbox left its former account: that account's credentials go with it.
        await db.flush()
        await _forget_grant_nobody_uses(db, former_grant_id)
    connector.status = ConnectorStatus.ACTIVE
    connector.scopes = sorted(granted)
    # Legacy readers keep a synchronized copy of the grant's credentials.
    connector.credentials_encrypted = encrypted
    connector.connector_metadata = _metadata(
        existing.connector_metadata if existing is not None else None,
        observation,
        gmail_read=owner_gmail is not None,
        keep_position=reconnection,
    )
    await db.commit()
    await db.refresh(connector)
    logger.info(
        "lia_mailbox_connected",
        user_id=str(user_id),
        connector_id=str(connector.id),
        reconnection=reconnection,
        owner_gmail_read=owner_gmail is not None,
    )
    return connector


async def _forget_grant_nobody_uses(db: AsyncSession, grant_id: UUID) -> None:
    """Delete a grant no connector is linked to any more; kept if one still is."""
    grant = await db.scalar(select(OAuthGrant).where(OAuthGrant.id == grant_id).with_for_update())
    still_used = await db.scalar(
        select(Connector.id).where(Connector.oauth_grant_id == grant_id).limit(1)
    )
    if grant is not None and still_used is None:
        await db.delete(grant)


async def _stored_facts(
    db: AsyncSession,
    user_id: UUID,
    account: ProviderIdentity,
    existing: Connector | None,
    *,
    observation: MailboxObservation,
    owner_gmail: OwnerGmail | None,
    acknowledged: bool,
) -> ConnectionFacts:
    """Join what LIA stores to what the provider said, inside the caller's transaction.

    The mailbox is held to its former account only while the person sees it connected
    (active, or in error and waiting to be reconnected). A row revoked with its type is
    shown to nobody: it is connected again as a first time, on any account.
    """
    # The one door of the address LIA answers and writes to (``users.verified_address``).
    owner_address = await verified_address_of(db, user_id)
    mailbox_grant_id = existing.oauth_grant_id if existing is not None else None
    grants = (await db.scalars(select(OAuthGrant).where(OAuthGrant.user_id == user_id))).all()
    held = existing is not None and existing.status in _HELD_TO_ITS_ACCOUNT
    known = (
        next((grant.subject for grant in grants if grant.id == mailbox_grant_id), None)
        if held
        else None
    )
    return ConnectionFacts(
        owner_email=owner_address or "",
        owner_verified=owner_address is not None,
        mailbox_address=observation.address,
        account_subject=account.subject,
        own_accounts=tuple(
            LinkedAccount(subject=grant.subject, email=grant.email)
            for grant in grants
            if grant.id != mailbox_grant_id
        ),
        owner_gmail=owner_gmail,
        messages_total=observation.messages_total,
        acknowledged=acknowledged,
        new_mailbox_max=settings.lia_mailbox_new_mailbox_max_messages,
        known_subject=known,
        other_instance_marker=observation.other_instance_marker,
    )


def _metadata(
    current: Mapping[str, Any] | None,
    observation: MailboxObservation,
    *,
    gmail_read: bool,
    keep_position: bool,
) -> dict[str, Any]:
    """The connector's metadata after an activation: a NEW dict, never a mutation.

    A history position belongs to ONE mailbox. A reconnection of the same account keeps
    the one it has, so what arrived while its grant was expired is read; anything else
    starts from the mailbox's position now.
    """
    kept = dict(current or {})
    position = (
        {}
        if keep_position and anchor_of(kept) is not None
        else anchor_metadata(MailboxAnchor(observation.history_id, datetime.now(UTC)))
    )
    return {
        **kept,
        **position,
        FIELD_OAUTH_ACCOUNT_EMAIL: observation.address,
        FIELD_LIA_MAILBOX_IDENTITY_CHECK: (
            IDENTITY_CHECK_CLEAR if gmail_read else IDENTITY_CHECK_UNKNOWN
        ),
    }


__all__ = [
    "IDENTITY_CHECK_CLEAR",
    "IDENTITY_CHECK_UNKNOWN",
    "INSTANCE_LABEL_PREFIX",
    "ConnectionFacts",
    "ConnectionRefusal",
    "ConnectionRefused",
    "LinkedAccount",
    "MailboxObservation",
    "OwnerGmail",
    "activate_lia_mailbox",
    "instance_label",
    "judge_connection",
    "mark_instance",
    "observe_mailbox",
    "owner_gmail_of",
    "read_owner_gmail",
    "reconnection_address",
]
