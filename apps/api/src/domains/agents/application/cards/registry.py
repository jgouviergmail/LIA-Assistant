"""Which card each application operation has, and what heads it (ADR-410).

One declared :class:`~.model.View` per operation that can ask, read by the
one engine; the boot refuses an operation that asks with none
(``completeness``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from src.domains.agents.application.cards.model import Nature, View
from src.domains.agents.application.cards.views_commitments import COMMITMENT_VIEWS
from src.domains.agents.application.cards.views_connections import CONNECTION_VIEWS
from src.domains.agents.application.cards.views_discussions import DISCUSSION_VIEWS
from src.domains.agents.application.cards.views_files import FILE_VIEWS
from src.domains.agents.application.cards.views_habits import HABIT_VIEWS
from src.domains.agents.application.cards.views_interests import INTEREST_VIEWS
from src.domains.agents.application.cards.views_journals import JOURNAL_VIEWS
from src.domains.agents.application.cards.views_knowledge import KNOWLEDGE_VIEWS
from src.domains.agents.application.cards.views_mcp import MCP_VIEWS
from src.domains.agents.application.cards.views_meetings import MEETING_VIEWS
from src.domains.agents.application.cards.views_memories import MEMORY_VIEWS
from src.domains.agents.application.cards.views_peers import PEER_VIEWS
from src.domains.agents.application.cards.views_personal import PERSONAL_VIEWS
from src.domains.agents.application.cards.views_relations import RELATION_VIEWS
from src.domains.agents.application.cards.views_reminders import REMINDER_VIEWS
from src.domains.agents.application.cards.views_routines import ROUTINE_VIEWS
from src.domains.agents.application.cards.views_settings import SETTINGS_VIEWS
from src.domains.agents.application.cards.views_skills import SKILL_VIEWS
from src.domains.agents.application.cards.views_style_psyche import STYLE_AND_PSYCHE_VIEWS
from src.domains.agents.application.cards.views_weather import WEATHER_ALERT_VIEWS
from src.domains.agents.application.cards.views_workboard import WORKBOARD_VIEWS
from src.domains.agents.display.icons import Icons

__all__ = ["FAMILIES", "OPERATION_VIEWS", "Family", "look_of"]


@dataclass(frozen=True, slots=True)
class Family:
    """What the cards of one family of things are headed with.

    Attributes:
        icon: The Material Symbols name the chat's card wears.
        emoji: What heads the card on a surface that draws no icon.
    """

    icon: str
    emoji: str


#: One entry per family a view names (``completeness`` refuses an unknown one).
FAMILIES: Final[Mapping[str, Family]] = {
    "account": Family(Icons.PACKAGE, "\N{PACKAGE}"),
    "bookmark": Family(Icons.STAR, "\N{BOOKMARK}"),
    "commitment": Family(Icons.HANDSHAKE, "\N{HANDSHAKE}"),
    "email": Family(Icons.EMAIL, "\N{ENVELOPE}\N{VARIATION SELECTOR-16}"),
    "gallery": Family(Icons.IMAGE, "\N{FRAME WITH PICTURE}\N{VARIATION SELECTOR-16}"),
    "habit": Family(Icons.DATE_RANGE, "\N{CLOCKWISE RIGHTWARDS AND LEFTWARDS OPEN CIRCLE ARROWS}"),
    "interest": Family(Icons.INTERESTS, "\N{ELECTRIC LIGHT BULB}"),
    "journal": Family(Icons.BOOK, "\N{NOTEBOOK WITH DECORATIVE COVER}"),
    "mcp": Family(Icons.EXTENSION, "\N{ELECTRIC PLUG}"),
    "meeting": Family(Icons.MEETING, "\N{STUDIO MICROPHONE}\N{VARIATION SELECTOR-16}"),
    "peer": Family(Icons.HANDSHAKE, "\N{HANDSHAKE}"),
    "relation": Family(Icons.GROUP, "\N{BUSTS IN SILHOUETTE}"),
    "sms": Family(Icons.SMS, "\N{SPEECH BALLOON}"),
    "phone": Family(Icons.PHONE, "\N{TELEPHONE RECEIVER}"),
    "health": Family(Icons.FAVORITE, "\N{HEAVY BLACK HEART}\N{VARIATION SELECTOR-16}"),
    "home": Family(Icons.LOCATION, "\N{HOUSE BUILDING}"),
    "device": Family(Icons.NOTIFICATIONS, "\N{MOBILE PHONE}"),
    "discussion": Family(Icons.FORUM, "\N{THOUGHT BALLOON}"),
    "ticket": Family(Icons.TASK, "\N{CLIPBOARD}"),
    "session": Family(Icons.PUBLIC, "\N{PERSONAL COMPUTER}"),
    "channel": Family(Icons.CHAT, "\N{LEFT SPEECH BUBBLE}\N{VARIATION SELECTOR-16}"),
    "connector": Family(Icons.LINK, "\N{LINK SYMBOL}"),
    "live": Family(Icons.VOICE, "\N{SPEAKING HEAD IN SILHOUETTE}\N{VARIATION SELECTOR-16}"),
    "memory": Family(Icons.SKILLS, "\N{BRAIN}"),
    "psyche": Family(Icons.MOOD, "\N{PERFORMING ARTS}"),
    "reminder": Family(Icons.REMINDER, "\N{BELL}"),
    "routine": Family(Icons.SCHEDULE, "\N{ALARM CLOCK}"),
    "settings": Family(Icons.SETTINGS, "\N{GEAR}\N{VARIATION SELECTOR-16}"),
    "skill": Family(Icons.EXTENSION, "\N{JIGSAW PUZZLE PIECE}"),
    "space": Family(Icons.FOLDER, "\N{BOOKS}"),
    "weather_alert": Family(Icons.STORMY, "\N{THUNDER CLOUD AND RAIN}\N{VARIATION SELECTOR-16}"),
    "writing_style": Family(Icons.NOTE, "\N{WRITING HAND}\N{VARIATION SELECTOR-16}"),
}

#: What a change of a thing and a removal put before the family's emoji — the
#: classic draft cards' own convention (``drafts/display.py``).
_CHANGE_MARK: Final = "\N{MEMO}"
_REMOVAL_MARK: Final = "\N{WASTEBASKET}\N{VARIATION SELECTOR-16}"


def _merged(*tables: Mapping[str, View]) -> Mapping[str, View]:
    """One table of every family's views; an operation declared twice stops the import."""
    merged: dict[str, View] = {}
    for table in tables:
        twice = sorted(merged.keys() & table.keys())
        if twice:
            raise ValueError(f"Application cards declared twice: {', '.join(twice)}")
        merged.update(table)
    return merged


#: The declared card of every migrated operation, by operation id.
OPERATION_VIEWS: Final[Mapping[str, View]] = _merged(
    SETTINGS_VIEWS,
    REMINDER_VIEWS,
    MEMORY_VIEWS,
    INTEREST_VIEWS,
    JOURNAL_VIEWS,
    HABIT_VIEWS,
    COMMITMENT_VIEWS,
    WEATHER_ALERT_VIEWS,
    STYLE_AND_PSYCHE_VIEWS,
    ROUTINE_VIEWS,
    KNOWLEDGE_VIEWS,
    FILE_VIEWS,
    MEETING_VIEWS,
    MCP_VIEWS,
    SKILL_VIEWS,
    PEER_VIEWS,
    RELATION_VIEWS,
    PERSONAL_VIEWS,
    DISCUSSION_VIEWS,
    WORKBOARD_VIEWS,
    CONNECTION_VIEWS,
)


def look_of(view: View) -> tuple[str, str]:
    """The emoji and the icon a view's card is headed with.

    The classic draft cards' convention: a removal wears the bin and a change
    of a thing the pencil; anything else — a creation, an act, a settings
    patch — wears its family's own.

    Args:
        view: The operation's declared card.

    Returns:
        ``(emoji, icon)``.
    """
    family = FAMILIES[view.family]
    if view.nature is Nature.DELETE:
        return f"{_REMOVAL_MARK}{family.emoji}", Icons.DELETE
    if view.nature is Nature.UPDATE and not view.flat:
        return f"{_CHANGE_MARK}{family.emoji}", Icons.EDIT
    return family.emoji, family.icon
