"""Recipient suggestions for « Send by e-mail » (ADR-321 amendment).

While a person types in the recipient field of the dialog, the contacts of the
connector they activated are offered by name, first name or phone number, and
the one picked puts its ADDRESS in the field. Without a contacts connector,
nothing is offered — the field stays a plain address field.

What each piece is, and why it is here:

- **The directory** is the address book read whole and cached by the contacts
  client (``clients/contact_directory``) — the providers' own searches match
  three different ways, so the match is done once, in ``recipient_match``.
- **The projection is kept per worker, keyed by the directory's version.** The
  measured cost of projecting 5 000 contacts is ~140 ms of CPU, far too much
  per keystroke; the match itself is ~12 ms. A keystroke asks the book's small
  STAMP first: when this worker already projected that version, neither the
  book nor the connector is opened. A contact written drops the cache, the
  next read is a new version, and the stale projection is replaced. Both
  computations run in a thread: CPU work never holds the event loop.
- **A read of the book is a CONSULTATION** of the person's contacts (ADR-263),
  recorded on the ``email_share`` surface when a provider was actually opened —
  a cache hit opened nothing and records nothing; a read that failed records
  ``failed``, never a silent success.
- **No model, no spend**: matching is deterministic, and the People, CardDAV
  and Graph contact reads are not billed calls.
- **One reading, several projections** (spec 2026-11-18): the SMS recipient
  field reads the same book through ``projected_directory`` with its own
  projection (the mobile lines), its own memo and its own read counter; it
  files no consultation — the person's own hand (owner decision 2026-10-30).
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

import structlog
from prometheus_client import Counter

from src.core.config import settings
from src.core.constants import (
    EMAIL_SHARE_DIRECTORY_READ_TIMEOUT_SECONDS,
    EMAIL_SHARE_RECIPIENT_PROJECTION_MEMO_MAX_ENTRIES,
    EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS,
    EMAIL_SHARE_RECIPIENT_SUGGESTIONS_MAX,
)
from src.domains.connectors.active_client import ActiveClient, open_active_client
from src.domains.connectors.clients.contact_directory import (
    ContactDirectory,
    directory_stamp,
)
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.provider_resolver import resolve_active_connector
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.email_share.recipient_match import (
    RecipientEntry,
    RecipientSuggestion,
    is_searchable,
    match_recipients,
    project_directory,
)
from src.domains.shared.consultation_sink import collector_is_active, consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.observability.metrics_email_share import (
    email_share_recipient_directory_reads_total,
)

logger = structlog.get_logger(__name__)

_CONTACTS_CATEGORY = "contacts"
#: The surface and section this module files its reads under (ADR-263).
_SURFACE = "email_share"
_SECTION = "contacts"


@dataclass(frozen=True, slots=True)
class RecipientSuggestions:
    """What the recipient field is offered for one query.

    Attributes:
        query: The query as received, so the field can tell a late answer from
            the one to what is typed now.
        suggestions: At most the published number, names first.
        truncated: The book was longer than the directory cap: some contacts
            are never suggested, and the list can say so.
    """

    query: str
    suggestions: list[RecipientSuggestion]
    truncated: bool


async def suggestions_available(user_id: UUID) -> bool:
    """Whether the account has a contacts connector to suggest from.

    Args:
        user_id: The account.

    Returns:
        True when a contacts connector is active.
    """
    return await _active_contacts_provider(user_id) is not None


async def _active_contacts_provider(user_id: UUID) -> ConnectorType | None:
    """The account's active contacts connector (the connector list is Redis-cached)."""
    async with DetachedConnectorService().unit_of_work() as connectors:
        return await resolve_active_connector(user_id, _CONTACTS_CATEGORY, connectors)


async def suggest_recipients(
    user_id: UUID, query: str, *, recorded: bool = True
) -> RecipientSuggestions:
    """The contacts to offer for what is being typed.

    Never raises: a book that cannot be read offers nothing, and the field
    remains a plain address field.

    Args:
        user_id: The account.
        query: One recipient being typed (a name, a first name, a number, the
            start of an address).
        recorded: File a live read of the book as a consultation (ADR-263) —
            False for the « Tools » section, whose reads are the person's own
            and are never filed (ADR-369, D5).

    Returns:
        The suggestions, possibly empty.
    """
    if not is_searchable(query, EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS):
        return RecipientSuggestions(query=query, suggestions=[], truncated=False)
    book = await projected_directory(
        user_id,
        _PROJECTIONS,
        project_directory,
        reads=email_share_recipient_directory_reads_total,
        recorded=recorded,
    )
    if book is None:
        return RecipientSuggestions(query=query, suggestions=[], truncated=False)
    entries, truncated = book
    found = await asyncio.to_thread(
        match_recipients,
        entries,
        query,
        limit=EMAIL_SHARE_RECIPIENT_SUGGESTIONS_MAX,
        min_chars=EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS,
    )
    return RecipientSuggestions(query=query, suggestions=found, truncated=truncated)


async def projected_directory[E](
    user_id: UUID,
    memo: DirectoryMemo[E],
    project: Callable[[list[dict[str, Any]]], list[E]],
    *,
    reads: Counter,
    recorded: bool,
) -> tuple[list[E], bool] | None:
    """The account's book, projected by ``project`` — from ``memo`` when it holds its version.

    Args:
        user_id: The account.
        memo: This worker's projections of this kind.
        project: What a book becomes for the field (addresses, mobile lines).
        reads: The read counter of the surface asking, labelled by outcome.
        recorded: File a live read as a consultation (ADR-263) — never for the person's
            own hand (owner decision 2026-10-30).

    Returns:
        The projection and whether the book was cut, or None when nothing can be read.
    """
    try:
        provider = await _active_contacts_provider(user_id)
    except Exception as error:  # The connectors could not be read: offer nothing.
        reads.labels(outcome="failed").inc()
        logger.warning(
            "contacts_directory_provider_unreadable",
            user_id=str(user_id),
            error_type=type(error).__name__,
        )
        return None
    if provider is None:
        reads.labels(outcome="no_connector").inc()
        return None
    stamp = await directory_stamp(
        user_id, provider.value, settings.email_share_directory_max_contacts
    )
    if stamp is not None:
        kept = memo.get((str(user_id), stamp.version))
        if kept is not None:
            reads.labels(outcome="cached").inc()
            return kept, stamp.truncated
    directory = await _read_directory(user_id, reads=reads, recorded=recorded)
    if directory is None:
        return None
    return await _projection(user_id, directory, memo, project), directory.truncated


async def _read_directory(
    user_id: UUID, *, reads: Counter, recorded: bool
) -> ContactDirectory | None:
    """The account's directory, recording the read when a provider was opened (and asked)."""
    started = perf_counter()
    try:
        async with asyncio.timeout(EMAIL_SHARE_DIRECTORY_READ_TIMEOUT_SECONDS):
            async with open_active_client(_CONTACTS_CATEGORY, user_id) as opened:
                if not isinstance(opened, ActiveClient):
                    reads.labels(outcome="no_connector").inc()
                    return None
                directory: ContactDirectory = await opened.client.list_email_directory(
                    settings.email_share_directory_max_contacts
                )
    except Exception as error:
        outcome = "timeout" if isinstance(error, TimeoutError) else "failed"
        reads.labels(outcome=outcome).inc()
        logger.warning(
            "contacts_directory_read_failed",
            user_id=str(user_id),
            outcome=outcome,
            error_type=type(error).__name__,
        )
        if recorded:
            await _record(user_id, started, failed=True)
        return None
    if directory.from_cache:
        reads.labels(outcome="cached").inc()
    else:
        reads.labels(outcome="live").inc()
        if recorded:
            await _record(user_id, started, failed=False)
    return directory


async def _record(user_id: UUID, started: float, *, failed: bool) -> None:
    """File one consultation of the account's contacts (ADR-263)."""
    async with _consultation_run():
        record_surface_consultations(
            surface=_SURFACE,
            user_id=user_id,
            opened=[_SECTION],
            failed=[_SECTION] if failed else (),
            duration_ms=int((perf_counter() - started) * 1000),
        )


@asynccontextmanager
async def _consultation_run() -> AsyncIterator[None]:
    """Publish a collector unless a run already collects.

    The register keeps only what a published collector gathers: a row recorded
    without one is dropped in silence (ADR-263) — and this route is a request
    of its own, never inside a turn.
    """
    if collector_is_active():
        yield
        return
    async with consultation_collector(f"email_share_contacts_{uuid4().hex[:12]}"):
        yield


class DirectoryMemo[E]:
    """Projections of the contacts book this worker keeps, most recently used last.

    Keyed by ``(account, directory version)``: a CACHE of a pure function of the book —
    never per-request state, the same key always maps to the same entries. One version per
    account, bounded by the number of entries it holds, not of books. Only the event loop
    reads and writes it; a projection runs in a thread.
    """

    def __init__(self) -> None:
        self._kept: OrderedDict[tuple[str, str], list[E]] = OrderedDict()

    def get(self, key: tuple[str, str]) -> list[E] | None:
        """The projection kept for ``key``, marked as just used, or None."""
        kept = self._kept.get(key)
        if kept is not None:
            self._kept.move_to_end(key)
        return kept

    def remember(self, key: tuple[str, str], entries: list[E]) -> None:
        """Keep a projection: one version per account, within the entry budget."""
        for stale in [k for k in self._kept if k[0] == key[0] and k != key]:
            del self._kept[stale]
        self._kept[key] = entries
        held = sum(len(kept) for kept in self._kept.values())
        while held > EMAIL_SHARE_RECIPIENT_PROJECTION_MEMO_MAX_ENTRIES and len(self._kept) > 1:
            _oldest, dropped = self._kept.popitem(last=False)
            held -= len(dropped)

    def clear(self) -> None:
        """Forget every projection (tests, and a worker that must start over)."""
        self._kept.clear()

    def __iter__(self) -> Iterator[tuple[str, str]]:
        return iter(self._kept)

    def __len__(self) -> int:
        return len(self._kept)


#: The address projections « Send by e-mail » and the Tools offer from.
_PROJECTIONS = DirectoryMemo[RecipientEntry]()
_remember = _PROJECTIONS.remember


async def _projection[E](
    user_id: UUID,
    directory: ContactDirectory,
    memo: DirectoryMemo[E],
    project: Callable[[list[dict[str, Any]]], list[E]],
) -> list[E]:
    """The projected book, projected once per version on this worker, in a thread."""
    if directory.version is None:
        return await asyncio.to_thread(project, directory.persons)
    key = (str(user_id), directory.version)
    kept = memo.get(key)
    if kept is not None:
        return kept
    entries = await asyncio.to_thread(project, directory.persons)
    memo.remember(key, entries)
    return entries


__all__ = [
    "DirectoryMemo",
    "RecipientSuggestions",
    "projected_directory",
    "suggest_recipients",
    "suggestions_available",
]
