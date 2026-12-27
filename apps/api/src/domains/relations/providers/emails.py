"""Mail exchanged with one person (Bloc C, B2).

Queried by ADDRESS, never by display name: the mail search matches a name
against MIME headers, which produces both misses and strangers. The addresses
come from the contact card, so the CRM's notion of identity stays the one
``fold_name`` defines.

**Three searches per address, and that is not an optimization oversight.** A
single "from OR to OR cc" query cannot survive the three providers:

- Apple — ``convert_imap_query`` builds an **AND** of criteria, so
  ``from:x to:x`` matches nothing at all;
- Microsoft — ``graph_mail_query`` routes to the **inbox** folder unless
  ``in:`` says otherwise, so sent mail is simply invisible;
- Gmail — space-separated operators are ANDed too.

So each direction is asked for on its own terms, and each answer carries the
direction that produced it. Being in COPY is being written to — dropping ``cc``
would hide every thread where the person was not the first recipient — which is
why ``cc:`` was taught to both converters rather than smuggled in as free text.
One failing search never blanks the others: part of an exchange is a lens with
a hole, an empty section is a false negative.

The window bounds RELEVANCE and what the provider scans, never quota: a search
costs one call whatever it spans. It rides ``after:``, one of the few operators
all three converters understand (Apple maps it to ``date_gte``, Microsoft to a
``receivedDateTime`` filter — or, beside a ``to:``/``cc:`` search Graph cannot
combine with a filter, to a check on each page of the newest-first results).

No count is reported: a provider page cannot prove how many messages exist
behind it, and ADR-185 forbids a count that is not exact.

Each LISTED message says where it stands in its conversation (ADR-379): a mail of
theirs the owner answered, a mail the owner sent that got a reply. One read for the
section, through the one door, while the mailbox is open — a message alone cannot say.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

import httpx
import structlog

from src.core.classification_projection import email_classification
from src.core.config import settings
from src.core.exceptions import MaxRetriesExceededError
from src.domains.connectors.mail_reply_states import reply_states_of
from src.domains.connectors.readable_mail import search_readable_mail
from src.domains.relations.providers.classification import capture_source, qualify_rows
from src.domains.relations.providers.client import open_category_client
from src.domains.relations.providers.schemas import ExchangedEmail
from src.domains.shared.lia_own_mail import lia_addresses_of

if TYPE_CHECKING:
    from uuid import UUID

logger = structlog.get_logger(__name__)

#: Direction → the query that finds it. `in:sent` is load-bearing for Microsoft
#: (inbox-by-default) and Apple (one IMAP folder at a time); the `to`/`cc` pair
#: is load-bearing everywhere, since none of the three can express an OR.
_DIRECTION_QUERIES: tuple[tuple[str, str], ...] = (
    ("received", "from:{address}"),
    ("sent", "in:sent to:{address}"),
    ("sent", "in:sent cc:{address}"),
)

#: The zone this contract speaks (``occurred_at`` is UTC): the instants a reply state
#: carries follow it, so a record a model reads never holds two zones.
_CONTRACT_ZONE: Final = "UTC"

#: Gmail's date format, understood by all three converters.
_AFTER_FORMAT = "%Y/%m/%d"

#: Shown when the provider gave no subject — never an empty line.
NO_SUBJECT = "(no subject)"

#: Sorting key for a message the provider dated unusably: it goes last, but it
#: is never dropped — that would hide real correspondence over a header quirk.
_UNDATED_SORT_KEY = datetime.min.replace(tzinfo=UTC)


def _occurred_at(message: dict[str, Any]) -> datetime | None:
    """Parse ``internalDate`` (epoch ms) — the shape all three providers emit."""
    raw = message.get("internalDate")
    if raw is None:
        return None
    try:
        return datetime.fromtimestamp(int(raw) / 1000, tz=UTC)
    except TypeError, ValueError, OSError, OverflowError:
        return None


def _excerpt(message: dict[str, Any]) -> str | None:
    """The provider's own preview, whitespace-collapsed and capped.

    Every provider returns one WITH the search — Gmail ``snippet``, Graph
    ``bodyPreview`` (through its normalizer), Apple likewise — so this costs no
    extra call, where reading the full body would cost one PER MESSAGE.

    Args:
        message: One normalized message.

    Returns:
        The excerpt, or ``None`` when the provider gave nothing usable. Never
        an empty string: a blank line would claim the message had no content.
    """
    raw = str(message.get("snippet") or "").strip()
    if not raw:
        return None
    collapsed = " ".join(raw.split())
    return collapsed[: settings.relations_provider_email_excerpt_max_chars] or None


def exchange_queries(address: str) -> list[tuple[str, str]]:
    """The searches that find one address's mail, each with the direction it finds.

    Args:
        address: The person's address.

    Returns:
        ``(direction, query)`` pairs, none of them bounded in time.
    """
    return [
        (direction, template.format(address=address)) for direction, template in _DIRECTION_QUERIES
    ]


def to_exchanged_email(message: dict[str, Any], direction: str) -> ExchangedEmail | None:
    """Map one normalized message onto the contract (None when unusable)."""
    message_id = str(message.get("id") or "").strip()
    if not message_id:
        return None  # nothing stable to key a row on
    subject = str(message.get("subject") or "").strip() or NO_SUBJECT
    return ExchangedEmail(
        id=message_id,
        direction=direction,
        subject=subject,
        occurred_at=_occurred_at(message),
        excerpt=_excerpt(message),
    )


async def _search_one(
    client: Any,
    query: str,
    direction: str,
    limit: int,
    user_id: UUID,
    lia_addresses: frozenset[str],
) -> list[tuple[ExchangedEmail, dict[str, Any]]]:
    """Run ONE directional search; a failure yields nothing, never raises.

    Each result travels with the message it was read from: the conversation of a
    listed message is looked up by what the provider said of it.

    LIA's own traffic is never an exchange with a contact, and the overview and the debrief
    are models: its SMS command e-mails (spec 2026-11-18: their subject is the sending code)
    and what it exchanged with the person from its own mailbox (spec 2026-12-23: a contact
    filed for that mailbox would tell LIA's own e-mails back). ``lia_addresses`` is that
    mailbox's (``lia_own_mail.lia_addresses_of``), empty when the account has none.

    Degrading per query is deliberate: a provider that refuses ``in:sent``
    would otherwise blank an exchange whose received half is perfectly
    readable. The caught set mirrors the briefing fetchers, including
    ``MaxRetriesExceededError`` — THE shape a tired provider takes in this
    codebase, and the one most likely to hit a third search.
    """
    try:
        found = await search_readable_mail(client, query, count=limit, lia_addresses=lia_addresses)
    except (
        TimeoutError,
        httpx.HTTPError,
        MaxRetriesExceededError,
        ValueError,
        KeyError,
    ) as exc:
        logger.info(
            "relations_email_search_degraded",
            user_id=str(user_id),
            direction=direction,
            error_type=type(exc).__name__,
        )
        return []
    return [
        (email, message)
        for message in found.messages
        if (email := to_exchanged_email(message, direction))
    ]


async def fetch_exchanged_emails(
    user_id: UUID, *, addresses: list[str], limit: int, window_days: int, now: datetime
) -> list[ExchangedEmail]:
    """Mail exchanged with one person, newest first, both directions.

    Args:
        user_id: Owner of the mailbox.
        addresses: The person's addresses, already capped by the caller.
        limit: Cap on returned items (also the per-search page size).
        window_days: How far back to search. Bounds relevance and the
            provider's scan — not quota, which counts CALLS.
        now: Timezone-aware UTC reference instant.

    Returns:
        Deduplicated messages, newest first; empty when no address was given.

    Raises:
        ProviderNotConfigured: When no mail connector is usable — an unasked
            question, which the caller renders differently from an empty one.
    """
    if not addresses:
        return []
    since = (now - timedelta(days=window_days)).strftime(_AFTER_FORMAT)
    seen: dict[str, tuple[ExchangedEmail, dict[str, Any]]] = {}
    async with open_category_client("email", user_id) as opened:
        client = opened.client
        # Which mailbox is LIA's own: asked once, for the whole exchange.
        lia_addresses = await lia_addresses_of(user_id)
        for address in addresses:
            for direction, search in exchange_queries(address):
                query = f"{search} after:{since}"
                for email, message in await _search_one(
                    client, query, direction, limit, user_id, lia_addresses
                ):
                    # Two addresses of one person can surface the same thread;
                    # the first sighting wins, so a message is listed once.
                    seen.setdefault(email.id, (email, message))
        ordered = sorted(
            seen.values(),
            key=lambda found: found[0].occurred_at or _UNDATED_SORT_KEY,
            reverse=True,
        )[:limit]
        # Only what the section lists is looked up, and while the mailbox is open.
        states = await reply_states_of(
            client,
            [message for _, message in ordered],
            lia_addresses=lia_addresses,
            user_timezone=_CONTRACT_ZONE,
        )
        source = capture_source(client, opened.connector_type)
    selected = [email for email, _ in ordered]
    annotations = await qualify_rows(
        [
            {
                "id": item.id,
                "subject": item.subject,
                "snippet": item.excerpt,
                "date": item.occurred_at.isoformat() if item.occurred_at else None,
            }
            for item in selected
        ],
        source=source,
        user_id=user_id,
        kind="email",
    )
    return [
        item.model_copy(
            update={
                "classification": email_classification(annotations.get(str(index))),
                "reply_state": states.get(item.id),
            }
        )
        for index, item in enumerate(selected)
    ]
