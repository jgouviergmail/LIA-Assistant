"""What the dashboard's greeting and synthesis may know of Focus and Theatre this week.

Read ONCE per text, for both prompts (the way the SMS are, E13): how many
sessions, how long, under which titles — the summary
``domains/shared/private_sessions`` renders for every surface, never a word of
what was written, said or reviewed there (owner rule 2026-11-18). The block is
part of the text's identity: a new session is a new greeting.

The read is filed under the briefing's consultation surface: a workspace
switched off opens nothing and records nothing, one that could not be read is
recorded as failed, never as an empty week.
"""

from __future__ import annotations

from datetime import UTC, datetime
from time import perf_counter
from zoneinfo import ZoneInfo

from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.shared.private_sessions import SESSION_KINDS, read_sessions, render_sessions
from src.domains.users.models import User


async def read_practice(user: User, user_tz: ZoneInfo) -> str:
    """The person's week in the private workspaces, for both dashboard prompts.

    Args:
        user: The person the dashboard speaks to.
        user_tz: Their display timezone, for the day a session is dated on.

    Returns:
        The rendered lines, or an empty string with nothing to tell.
    """
    started = perf_counter()
    now = datetime.now(UTC)
    opened: list[str] = []
    failed: list[str] = []
    lines: list[str] = []
    for kind in SESSION_KINDS:
        summary = await read_sessions(kind, user.id, now=now)
        if summary.status == "disabled":
            continue
        opened.append(kind)
        if summary.status == "unavailable":
            failed.append(kind)
            continue
        lines.extend(render_sessions(summary, tz=user_tz))
    if opened:
        record_surface_consultations(
            surface="briefing",
            user_id=user.id,
            opened=opened,
            failed=failed,
            duration_ms=int((perf_counter() - started) * 1000),
        )
    return "\n".join(lines)


__all__ = ["read_practice"]
