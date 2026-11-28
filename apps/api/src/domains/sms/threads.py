"""A thread is a person: a person's spellings and what was sent to them, one conversation.

The archive keys a message by the digest of ONE spelling of its counterpart (``Alice``,
``+33 6…``, ``06…``), and a sent SMS by its recipient's line. Which spellings are one person is
decided at READ time from the identities the archive already resolves (``display_identities``:
every distinct sender, outside SQL, under ``SMS_DISPLAY_MAX_SENDERS``), never stored in clear:

- the person a sender resolves to (``person:`` + the relations' key, ADR-185's one rule);
- else the line a number reads as, whatever its spelling (``line:`` + E.164);
- else the spelling itself (``raw:`` + its digest).

SQL receives the grouping as an ephemeral expression over ``sender_hash`` naming opaque groups
(``g0``, ``g1``…): no name reaches a query. Beyond the bound, or with no identity at all, readers
fall back to one thread per spelling and say so.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, Select, case, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ResourceNotFoundError
from src.domains.sms.display_identities import DisplayIdentities, display_identities
from src.domains.sms.identity import SenderIdentity
from src.domains.sms.models import SmsMessage
from src.domains.telephony.phone_numbers import read_line


def group_key(sender: str, digest: str, identity: SenderIdentity) -> str:
    """The thread a sender belongs to.

    Args:
        sender: The sender as received (a sent SMS: its recipient's line).
        digest: The sender's archive digest.
        identity: What the sender resolved to.

    Returns:
        ``person:<key>`` for a resolved identity, ``line:<E.164>`` for a number, ``raw:<digest>``
        otherwise. An ambiguous, incomplete or unavailable resolution never merges.
    """
    if identity.state == "resolved" and identity.relation_key:
        return f"person:{identity.relation_key}"
    line = read_line(sender).e164
    if line is not None:
        return f"line:{line}"
    return f"raw:{digest}"


@dataclass(frozen=True, slots=True)
class ThreadMap:
    """Which digests are one conversation, under one resolution of the identities.

    Attributes:
        fingerprint: Keyed digest of the identity map; a cursor carries it.
        keys: Every digest of the selection and its thread key.
        identities: The resolution the keys come from (labels), when a reader needs it.
    """

    fingerprint: str
    keys: Mapping[str, str]
    identities: DisplayIdentities | None = None

    def members(self, digest: str) -> tuple[str, ...]:
        """Every digest of the thread ``digest`` belongs to, ``digest`` alone when unmapped."""
        key = self.keys.get(digest)
        if key is None:
            return (digest,)
        return tuple(sorted(member for member, value in self.keys.items() if value == key))

    def ordinal_by_digest(self) -> dict[str, int]:
        """One ordinal per thread, the same for every digest of it."""
        ordinals: dict[str, int] = {}
        for key in sorted(set(self.keys.values())):
            ordinals[key] = len(ordinals)
        return {digest: ordinals[key] for digest, key in self.keys.items()}

    def partition(self) -> ColumnElement[str]:
        """The SQL expression a window partitions by: an opaque group, or the digest itself."""
        ordinals = self.ordinal_by_digest()
        if not ordinals:
            return SmsMessage.sender_hash.expression
        return case(
            {digest: f"g{ordinal}" for digest, ordinal in ordinals.items()},
            value=SmsMessage.sender_hash,
            else_=SmsMessage.sender_hash,
        )


async def thread_map(
    db: AsyncSession,
    owner: UUID,
    statement: Select[tuple[SmsMessage]],
    revision: int,
    *,
    assistant: bool,
) -> ThreadMap | None:
    """Resolve the threads of a selection, or None when they cannot all be read.

    The session's read transaction ends before the identities are resolved (no transaction
    across a provider call); the caller re-checks its read authority before publishing.

    Args:
        db: The reader's session.
        owner: The account.
        statement: The selection whose senders are grouped (its direction, its window).
        revision: The read authority revision, revalidated after resolution.
        assistant: Resolve under the assistant's consent (its reads) or the person's.

    Returns:
        The thread map, or None for an empty selection or one with more distinct senders than
        ``SMS_DISPLAY_MAX_SENDERS``: the reader then keeps one thread per spelling.
    """
    identities = await display_identities(
        db, owner, statement, revision, assistant=assistant, refuse_overflow=False
    )
    if identities is None:
        return None
    keys = {
        digest: group_key(identities.senders[digest], digest, identity)
        for digest, identity in identities.by_hash.items()
    }
    return ThreadMap(fingerprint=identities.fingerprint, keys=keys, identities=identities)


async def thread_digests_of(
    db: AsyncSession, owner: UUID, message_id: UUID, threads: ThreadMap | None
) -> tuple[str, ...]:
    """The digests of the thread one of the owner's SMS belongs to.

    Raises:
        ResourceNotFoundError: The SMS is not the owner's.
    """
    digest = await db.scalar(
        select(SmsMessage.sender_hash).where(
            SmsMessage.user_id == owner, SmsMessage.id == message_id
        )
    )
    if digest is None:
        raise ResourceNotFoundError("sms_sender", message_id)
    return threads.members(digest) if threads is not None else (digest,)
