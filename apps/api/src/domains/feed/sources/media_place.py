"""Where the person's Media is read (ADR-422): their choices, their country, its zone.

The Media section's own resolution, asked of its one door (``media/person_place.py``): one
short session, the choices detached from it.
"""

from __future__ import annotations

from src.domains.feed.sources.base import SourceContext
from src.domains.media.person_place import MediaPlace, read_person_place


async def media_place(ctx: SourceContext) -> MediaPlace | None:
    """The person's Media country, zone and choices; None when the country is no longer served.

    Args:
        ctx: The feed's context.

    Returns:
        The place, or None.
    """
    return await read_person_place(ctx.user.id, ctx.language)


__all__ = ["MediaPlace", "media_place"]
