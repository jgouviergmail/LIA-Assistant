"""What a person RECEIVED from their peers since an instant: one statement per kind.

The peers' own visibility, written once for every reader of « what reached me » (the feed,
ADR-422): only what reached the reader, never from a peer they blocked, never from a peer whose
name cannot be read (the rule of :func:`history_queries.delivered_with_peer`). Each statement
carries the peer's display name and ends its ordering on the primary key.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Select, SQLColumnExpression, func, or_, select

from src.domains.peers.capability_contracts import TransferStatus
from src.domains.peers.capability_models import PeerCapabilityTransfer
from src.domains.peers.constants import PEER_UNKNOWN_DISPLAY_NAME
from src.domains.peers.history_queries import delivered_with_peer
from src.domains.peers.models import (
    PeerBlock,
    PeerConnection,
    PeerConnectionStatus,
    PeerDomainShare,
    PeerImageShare,
    PeerMessage,
)
from src.domains.users.models import User

#: A transfer that brought something: installed whole, or in part.
_ARRIVED = (TransferStatus.INSTALLED.value, TransferStatus.PARTIAL.value)


def _peer_name() -> ColumnElement[str]:
    return func.btrim(User.full_name).label("peer_name")


def _from_visible_peer(
    user_id: UUID, peer: SQLColumnExpression[UUID | None]
) -> tuple[ColumnElement[bool], ...]:
    """The peer (joined as ``User``) is neither blocked by the reader nor nameless."""
    blocked = select(PeerBlock.blocked_id).where(PeerBlock.blocker_id == user_id)
    return (
        peer.not_in(blocked),
        func.btrim(User.full_name) != "",
        func.btrim(User.full_name) != PEER_UNKNOWN_DISPLAY_NAME,
    )


def received_messages_stmt(
    user_id: UUID, since: datetime
) -> Select[tuple[UUID, str, str | None, datetime | None]]:
    """The relayed messages delivered to ``user_id`` since ``since``: id, peer, text, instant.

    The text is the one delivered (``delivered_text``), absent once it expired.
    """
    _, visible = delivered_with_peer(user_id)
    return (
        select(
            PeerMessage.id,
            _peer_name(),
            PeerMessage.delivered_text,
            PeerMessage.delivered_at.label("at"),
        )
        .join(User, User.id == PeerMessage.sender_id)
        .where(*visible, PeerMessage.recipient_id == user_id, PeerMessage.delivered_at >= since)
        .order_by(PeerMessage.delivered_at.desc(), PeerMessage.id.asc())
    )


def received_images_stmt(
    user_id: UUID, since: datetime
) -> Select[tuple[UUID, str, UUID | None, datetime]]:
    """The images shared with ``user_id`` since ``since``: id, peer, its copy, instant.

    The copy (``attachment_id``) is absent once it expired or was deleted.
    """
    return (
        select(
            PeerImageShare.id,
            _peer_name(),
            PeerImageShare.attachment_id,
            PeerImageShare.created_at.label("at"),
        )
        .join(User, User.id == PeerImageShare.sender_id)
        .where(
            PeerImageShare.recipient_id == user_id,
            PeerImageShare.created_at >= since,
            *_from_visible_peer(user_id, PeerImageShare.sender_id),
        )
        .order_by(PeerImageShare.created_at.desc(), PeerImageShare.id.asc())
    )


def received_capabilities_stmt(
    user_id: UUID, since: datetime
) -> Select[tuple[UUID, str, str, str, str, datetime | None]]:
    """The capabilities a peer passed to ``user_id`` that arrived since ``since``.

    Columns: id, peer, its kind, its name, its status (installed or partial), instant.
    """
    return (
        select(
            PeerCapabilityTransfer.id,
            _peer_name(),
            PeerCapabilityTransfer.kind,
            PeerCapabilityTransfer.name,
            PeerCapabilityTransfer.status,
            PeerCapabilityTransfer.transferred_at.label("at"),
        )
        .join(User, User.id == PeerCapabilityTransfer.sender_id)
        .where(
            PeerCapabilityTransfer.recipient_id == user_id,
            PeerCapabilityTransfer.status.in_(_ARRIVED),
            PeerCapabilityTransfer.transferred_at >= since,
            *_from_visible_peer(user_id, PeerCapabilityTransfer.sender_id),
        )
        .order_by(PeerCapabilityTransfer.transferred_at.desc(), PeerCapabilityTransfer.id.asc())
    )


def opened_shares_stmt(
    user_id: UUID, since: datetime
) -> Select[tuple[UUID, str, str, str, datetime]]:
    """The domains a peer opened to ``user_id`` (or changed the level of) since ``since``.

    Columns: id, peer, domain, level, instant — on a connection still accepted.
    """
    return (
        select(
            PeerDomainShare.id,
            _peer_name(),
            PeerDomainShare.domain,
            PeerDomainShare.level,
            PeerDomainShare.updated_at.label("at"),
        )
        .join(PeerConnection, PeerConnection.id == PeerDomainShare.connection_id)
        .join(User, User.id == PeerDomainShare.owner_user_id)
        .where(
            or_(PeerConnection.user_a_id == user_id, PeerConnection.user_b_id == user_id),
            PeerConnection.status == PeerConnectionStatus.ACCEPTED.value,
            PeerDomainShare.owner_user_id != user_id,
            PeerDomainShare.updated_at >= since,
            *_from_visible_peer(user_id, PeerDomainShare.owner_user_id),
        )
        .order_by(PeerDomainShare.updated_at.desc(), PeerDomainShare.id.asc())
    )


def has_accepted_connection_stmt(user_id: UUID) -> Select[tuple[bool]]:
    """Whether ``user_id`` has a peer: one accepted connection."""
    return select(
        select(PeerConnection.id)
        .where(
            or_(PeerConnection.user_a_id == user_id, PeerConnection.user_b_id == user_id),
            PeerConnection.status == PeerConnectionStatus.ACCEPTED.value,
        )
        .exists()
    )
