"""The listener's week in Focus and Theatre, for the personal corner (owner rule 2026-11-18).

How many sessions, how long, under which titles: the summary
``domains/shared/private_sessions`` renders for every surface, as ONE fact per
workspace — never a word written, said or reviewed there, and identical titles
told once. A rehearsal is named after a difficult conversation, so the Theatre
fact is SENSITIVE: voiced only while the listener is alone.

Each read opens its own short session through the workspace's reader (ADR-304).
"""

from __future__ import annotations

from datetime import datetime, tzinfo
from uuid import UUID

from src.domains.radio.facts import FactKind, Sensitivity
from src.domains.radio.personal import PersonalDraft, digest
from src.domains.shared.consultation_surfaces import SourceNotOpened
from src.domains.shared.private_sessions import SessionKind, read_sessions, render_sessions


async def _week(
    kind: SessionKind, sensitivity: Sensitivity, user_id: UUID, *, now: datetime, tz: tzinfo
) -> list[PersonalDraft]:
    """One workspace's week as a single draft, or none with nothing to tell.

    Raises:
        SourceNotOpened: The workspace is switched off (the operator's switch, asked
            by its reader): nothing was read, so the day files no consultation.
        RuntimeError: The workspace could not be read — the day names a blind
            source, it never reads it as an empty week.
    """
    summary = await read_sessions(kind, user_id, now=now)
    if summary.status == "disabled":
        raise SourceNotOpened(kind)
    if summary.status == "unavailable":
        raise RuntimeError(f"{kind}_sessions_unavailable")
    lines = render_sessions(summary, tz=tz)
    if not lines:
        return []
    text = "\n".join(lines)
    # Keyed by what it says: a week that changed is news again, an unchanged one is not.
    return [PersonalDraft(FactKind.PRACTICE, text, f"{kind}:{digest(text)}", sensitivity)]


async def read_focus(user_id: UUID, *, now: datetime, tz: tzinfo) -> list[PersonalDraft]:
    """The listener's Focus sessions this week.

    Args:
        user_id: The listener.
        now: The current instant (aware).
        tz: The listener's timezone.

    Returns:
        At most one draft.
    """
    return await _week("focus", Sensitivity.PERSONAL, user_id, now=now, tz=tz)


async def read_theatre(user_id: UUID, *, now: datetime, tz: tzinfo) -> list[PersonalDraft]:
    """The listener's Theatre rehearsals this week.

    Args:
        user_id: The listener.
        now: The current instant (aware).
        tz: The listener's timezone.

    Returns:
        At most one draft.
    """
    return await _week("theatre", Sensitivity.SENSITIVE, user_id, now=now, tz=tz)


__all__ = ["read_focus", "read_theatre"]
