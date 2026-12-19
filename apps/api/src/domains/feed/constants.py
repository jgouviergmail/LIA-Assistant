"""The feed's vocabulary: its kinds, the grounds its cards wear, and the bounds of a key
(ADR-422).

``FeedKind`` is the closed list of what a card may be; ``FeedGround`` the closed list of the
grounds the person chooses for a kind's cards. Its declaration order is the order the
web draws the filters in and the tie-break of the mix. The web mirrors it as a closed list
(``test_web_closed_lists_guard.py``): a kind added here goes to the page in the same change.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final


class FeedKind(StrEnum):
    """What a card of the feed is."""

    EMAIL = "email"
    EVENT = "event"
    TASK = "task"
    SMS = "sms"
    REMINDER = "reminder"
    BIRTHDAY = "birthday"
    WEATHER = "weather"
    TV = "tv"
    CINEMA = "cinema"
    STREAM = "stream"
    NEWS = "news"
    MEETING = "meeting"
    WORKBOARD = "workboard"
    HEALTH = "health"
    INITIATIVE = "initiative"
    DISCUSSION = "discussion"
    INTEREST = "interest"
    ROUTINE = "routine"
    PEER_MESSAGE = "peer_message"
    PEER_SHARE = "peer_share"


class FeedGround(StrEnum):
    """The ground a kind's cards wear, chosen by the person (owner, 2026-12-14): none, or a light
    tint. A failed scheduled action wears red whatever its kind's (a state, not a choice)."""

    NONE = "none"
    BLUE = "blue"
    GREEN = "green"
    RED = "red"
    ORANGE = "orange"
    VIOLET = "violet"
    YELLOW = "yellow"


#: The grounds before the person chose (owner, 2026-12-14: proactive notifications and reminders
#: stand out in red, proactive discussions in blue); every other kind wears none.
FEED_GROUNDS_DEFAULT: Final[Mapping[FeedKind, FeedGround]] = MappingProxyType(
    {
        FeedKind.INITIATIVE: FeedGround.RED,
        FeedKind.REMINDER: FeedGround.RED,
        FeedKind.DISCUSSION: FeedGround.BLUE,
    }
)


def default_ground(kind: FeedKind) -> FeedGround:
    """A kind's ground before the person chose one."""
    return FEED_GROUNDS_DEFAULT.get(kind, FeedGround.NONE)


#: The longest ``FeedKind`` value a row may carry (``peer_message``, with room to grow).
FEED_KIND_MAX_LENGTH: Final = 32
#: The longest occurrence key: provider identifiers and an instant, never content.
FEED_ITEM_KEY_MAX_LENGTH: Final = 512

#: Kinds whose source door records its own consultation (the weather page's doors bill and
#: file their reading themselves): the feed never files them a second time.
SELF_RECORDING_KINDS: Final[frozenset[FeedKind]] = frozenset({FeedKind.WEATHER})

#: Kinds whose card opens nothing (owner decision 2026-12-14): LIA's own notifications.
NOT_CLICKABLE_KINDS: Final[frozenset[FeedKind]] = frozenset(
    {FeedKind.INITIATIVE, FeedKind.DISCUSSION, FeedKind.INTEREST}
)

#: The register's surface key for the feed's readings (``shared/consultation_surfaces``).
FEED_CONSULTATION_SURFACE: Final = "feed"

#: A card's title and excerpt, cut on a word with their ellipsis (``core/text_clip``): a card
#: is read at a glance, the item itself opens whole in its page.
FEED_TITLE_MAX_CHARS: Final = 120
FEED_EXCERPT_MAX_CHARS: Final = 280
#: A text a card carries whole (owner, 2026-12-14: a message LIA sent cannot be opened to read the
#: rest, a film's synopsis has room beside its poster): bounded only against a runaway.
FEED_WHOLE_TEXT_MAX_CHARS: Final = 4000
