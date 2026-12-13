"""What a proactive notification opens from: the conversation it lands in (ADR-407).

A notification dropped in the middle of a discussion, out of any context, reads as noise
(owner request 2026-12-08): the interest notification and the heartbeat's open from where
the conversation stands. This module is their ONE door:

- :func:`read_opening_exchanges` reads the last exchanges through the door every
  out-of-turn writer shares (``conversations.recent_exchanges``), only once a message is
  about to be written; files the read as a consultation on the surface that made it, like
  the owner call's (ADR-263); and says an unreadable conversation as such, never as an
  empty one;
- :func:`render_exchanges` gives a model one line an exchange, stamped in the person's zone
  by the one stamp of ADR-381, its scaffolds a versioned lines file
  (``recent_exchanges_lines``).

It lives here, not in ``conversations``: ``shared`` already reads ``conversations``, and
the consultation register is a ``shared`` seam — ``conversations`` reading it back would
close an import cycle.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import tzinfo
from functools import lru_cache
from time import perf_counter
from typing import Final
from uuid import UUID

import structlog

from src.core.html_markdown import html_to_markdown
from src.core.markup_detection import looks_like_html
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.conversations.recent_exchanges import Exchange, read_recent_exchanges
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.llm.message_view import written_stamp

logger = structlog.get_logger(__name__)

#: The section a notification's read of the conversation is filed under, on every surface
#: that opens from it (as the owner call's context section is).
EXCHANGES_SECTION: Final = "recent_exchanges"

#: What reads where the conversation stands once a message is about to be written: the
#: exchanges, oldest first; none when there is nothing to open from; None when they could
#: not be read.
ConversationReading = Callable[[], Awaitable[tuple[Exchange, ...] | None]]


def readable_text(stored: str) -> str:
    """What a model reads of a stored message: an HTML answer as Markdown, other text as is.

    Args:
        stored: The message as archived (an HTML answer or card, Markdown, or plain).

    Returns:
        Its words; HTML goes through the one door that turns it into text (ADR-291).
    """
    return html_to_markdown(stored) if looks_like_html(stored) else stored


async def no_conversation() -> tuple[Exchange, ...] | None:
    """Nothing to open from: nothing is read, nothing is filed.

    Returns:
        No exchange.
    """
    return ()


async def read_opening_exchanges(
    user_id: UUID,
    *,
    surface: str,
    limit: int,
    max_chars: int,
) -> tuple[Exchange, ...] | None:
    """Where the conversation a notification lands in stands: its last exchanges.

    Args:
        user_id: The person.
        surface: The consultation surface the read is filed on (it declares
            :data:`EXCHANGES_SECTION` in its vocabulary).
        limit: The most exchanges read; 0 reads none, and files nothing.
        max_chars: The most characters an exchange keeps.

    Returns:
        The exchanges, oldest first; None when they could not be read — said to the
        writer as such, never shown as an empty conversation.
    """
    if not limit:
        return ()
    started = perf_counter()
    try:
        exchanges = await read_recent_exchanges(
            user_id, flatten=readable_text, limit=limit, max_chars=max_chars
        )
    except Exception as error:  # noqa: BLE001 — the opening never stops a notification
        _file_read(surface, user_id, failed=True, started=started)
        logger.warning(
            "opening_exchanges_unreadable",
            surface=surface,
            user_id=str(user_id),
            error_type=type(error).__name__,
        )
        return None
    _file_read(surface, user_id, failed=False, started=started)
    return tuple(exchanges)


def _file_read(surface: str, user_id: UUID, *, failed: bool, started: float) -> None:
    """File one read of the person's last exchanges on the surface that made it."""
    record_surface_consultations(
        surface=surface,
        user_id=str(user_id),
        opened=[EXCHANGES_SECTION],
        failed=[EXCHANGES_SECTION] if failed else (),
        duration_ms=int((perf_counter() - started) * 1000),
    )


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The scaffolds a model reads the conversation through (``key|template``), read once."""
    return dict(parse_prompt_sections(read_prompt_file("recent_exchanges_lines"), 2))


#: Who wrote an exchange, as the archive names them, and the line naming them.
_SPEAKERS: Final = {"user": "speaker_user", "assistant": "speaker_assistant"}


def render_exchanges(exchanges: tuple[Exchange, ...] | None, zone: tzinfo) -> str:
    """Where the conversation stands, as a model reads it: one line an exchange.

    Args:
        exchanges: The exchanges, oldest first; None when they could not be read.
        zone: The person's display zone, the one the present is told in.

    Returns:
        One line an exchange, oldest first, each starting with when it was written in
        the person's zone (ADR-381); the line saying there is none, or that they could
        not be read.
    """
    lines = _lines()
    if exchanges is None:
        return lines["exchanges_unreadable"]
    said = [
        lines["exchange"].format(
            stamp=written_stamp(exchange.written_at, zone) if exchange.written_at else "",
            speaker=lines[_SPEAKERS[exchange.role]],
            text=exchange.text,
        )
        for exchange in exchanges
        if exchange.role in _SPEAKERS and exchange.text
    ]
    return "\n".join(said) if said else lines["no_recent_exchange"]


__all__ = [
    "EXCHANGES_SECTION",
    "ConversationReading",
    "no_conversation",
    "read_opening_exchanges",
    "readable_text",
    "render_exchanges",
]
