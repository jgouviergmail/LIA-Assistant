"""One voice session at a time, whatever its door (owner rule 2026-12-16).

A Live session — delegated or direct, opened by a browser, a device or a
rehearsal — and a phone call — to the person or placed on their behalf —
exclude each other: nothing starts while one is under way, because several
vendors bill by the MINUTE and a forgotten connection costs while nobody
speaks. A Live session ASLEEP holds no provider connection and costs nothing:
it blocks nothing, and the next start closes it (ADR-329).

The Live session store lives in ``domains/live``, which already imports
``domains/telephony``; telephony asking Live back would close a cycle. So Live
OFFERS its two sides here: whether a session is awake, and the closing of a
sleeping one. This module imports nothing of either domain; the boot installs
both sides (``startup/voice_exclusivity``, ADR-270) and refuses to start
without them, so a process that serves calls never answers « no session » for
want of a reader.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

#: Whether the account holds an AWAKE Live session right now.
LiveActivityReader = Callable[[UUID], Awaitable[bool]]

#: Close the account's Live session when it sleeps; nothing otherwise. Never raises.
SleepingSessionCloser = Callable[[UUID], Awaitable[None]]

_reader: LiveActivityReader | None = None
_closer: SleepingSessionCloser | None = None


def install_live_activity_reader(reader: LiveActivityReader) -> None:
    """Let the voice doors ask whether a Live session is awake.

    Called once, by the boot (ADR-270).

    Args:
        reader: Live's own reader of its session store.

    Raises:
        RuntimeError: When another reader was installed before.
    """
    global _reader  # noqa: PLW0603 — one seam, installed once, by the boot
    if _reader is not None and _reader is not reader:
        raise RuntimeError("a Live activity reader is already installed; refusing a second one")
    _reader = reader


def install_sleeping_session_closer(closer: SleepingSessionCloser) -> None:
    """Let a call close a sleeping Live session before it dials.

    Called once, by the boot (ADR-270).

    Args:
        closer: Live's own closing of a sleeping session.

    Raises:
        RuntimeError: When another closer was installed before.
    """
    global _closer  # noqa: PLW0603 — one seam, installed once, by the boot
    if _closer is not None and _closer is not closer:
        raise RuntimeError("a sleeping-session closer is already installed; refusing a second one")
    _closer = closer


def assert_live_seam_installed() -> None:
    """Refuse a process whose voice doors could not see, or close, a Live session.

    Raises:
        RuntimeError: Naming the side that was not installed.
    """
    if _reader is None:
        raise RuntimeError(
            "no Live activity reader installed: a phone call could start beside a live session"
        )
    if _closer is None:
        raise RuntimeError(
            "no sleeping-session closer installed: a call would leave a sleeping session open"
        )


async def live_session_awake(user_id: UUID) -> bool:
    """Whether the account holds an awake Live session.

    Before the boot installed the reader (a script, a narrow unit test), no
    session can be seen and the answer is False: the boot's assert is what
    guarantees a serving process never runs without it.

    Args:
        user_id: The account.

    Returns:
        True while a Live session of the account is awake.
    """
    return False if _reader is None else await _reader(user_id)


async def close_sleeping_live_session(user_id: UUID) -> None:
    """Close the account's sleeping Live session, when it has one — a call is about to start.

    A no-op before the boot installed the closer; the closer itself never
    raises (a sleeping session holds no connection: a failed closing costs
    nothing, and its wake is refused while the call runs).

    Args:
        user_id: The account.
    """
    if _closer is not None:
        await _closer(user_id)


__all__ = [
    "LiveActivityReader",
    "SleepingSessionCloser",
    "assert_live_seam_installed",
    "close_sleeping_live_session",
    "install_live_activity_reader",
    "install_sleeping_session_closer",
    "live_session_awake",
]
