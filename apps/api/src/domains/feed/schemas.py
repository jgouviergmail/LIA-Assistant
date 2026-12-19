"""The feed's wire shapes (ADR-422).

A card carries STRUCTURED facts: the person's own words (a mail's subject, an article's title,
a message's excerpt) and ``label_key`` facts the page resolves in its language, never a sentence
translated here (ADR-323). Its ``target`` says what to open, never an address: the page builds
the address from the target with the doors it already uses for the same items.
"""

from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue

from src.domains.feed.constants import FEED_ITEM_KEY_MAX_LENGTH, FeedGround, FeedKind
from src.domains.shared.run_cost import RunCost

#: How a source answered: it read and found cards, it read and found none, it could not read.
SourceStatus = Literal["used", "empty", "unavailable"]

#: Why a source that looked has nothing yet, when it can say: its preparation runs and its result
#: is coming (``preparing``: a TV guide's first read, a Stream catalogue's build under way; the
#: feed's update asks Media for both).
SourceNote = Literal["preparing"]

#: What a card may open in the application, the page mapping each one to its own address.
TargetType = Literal[
    "calendar_event",
    "mail",
    "task",
    "sms",
    "reminders",
    "contact",
    "weather",
    "media",
    "news_article",
    "meeting",
    "workboard_ticket",
    "health",
    "routines",
    "peer_messages",
    "peer_share",
]

#: What a card's picture is: a picture proxied by the application, an article's picture (its
#: reference, drawn by the News illustration), a weather scene, a series of daily values, or the
#: logos of streaming platforms.
IllustrationType = Literal["image", "news", "weather", "health_series", "platforms"]

#: What a fact interpolates: a word, a number, a flag, a few words (a film's genres), or nothing.
FactValue = str | int | float | bool | list[str] | None


class FeedFact(BaseModel):
    """One fact of a card, worded by the page in its language."""

    model_config = ConfigDict(frozen=True)

    label_key: str = Field(description="i18n key the page resolves (under `feed.facts`).")
    values: dict[str, FactValue] = Field(
        default_factory=dict, description="The values the key interpolates."
    )


class FeedIllustration(BaseModel):
    """A card's picture."""

    model_config = ConfigDict(frozen=True)

    type: IllustrationType = Field(description="What the picture is.")
    url: str | None = Field(
        default=None, description="A picture's address, served by the application's own proxy."
    )
    data: dict[str, JsonValue] = Field(
        default_factory=dict, description="What a drawn picture needs (a condition, daily values)."
    )


class FeedLink(BaseModel):
    """An address a card cites, named as its source names it (an interest's sources)."""

    model_config = ConfigDict(frozen=True)

    label: str = Field(description="What the link reads: its site, as the message named it.")
    url: str = Field(description="The address, an http(s) one.")


class FeedTarget(BaseModel):
    """What a card opens: a type and the identifiers its page reads."""

    model_config = ConfigDict(frozen=True)

    type: TargetType = Field(description="The page or item the card opens.")
    params: dict[str, str] = Field(
        default_factory=dict, description="The identifiers the page's address carries."
    )


class FeedCardDraft(BaseModel):
    """A card as its source drew it, before the feed dates it."""

    model_config = ConfigDict(frozen=True)

    kind: FeedKind = Field(description="What the card is.")
    item_key: str = Field(
        max_length=FEED_ITEM_KEY_MAX_LENGTH,
        description="The occurrence the card tells (identifiers only): one key, one card.",
    )
    variant: str | None = Field(
        default=None,
        description="Which face of its kind (a routine's run or next, a forecast's day).",
    )
    occurred_at: AwareDatetime | None = Field(
        default=None,
        description="The item's own instant (received, published, due, airing); orders a kind.",
    )
    title: str = Field(description="The card's title, in the item's own words.")
    excerpt: str | None = Field(
        default=None,
        description=(
            "The item's own words: a short excerpt, or the whole text when the card is all there "
            "is to read (a message LIA sent, a film's synopsis), its paragraphs kept."
        ),
    )
    facts: tuple[FeedFact, ...] = Field(
        default=(), description="The useful facts, worded by the page."
    )
    illustration: FeedIllustration | None = Field(default=None, description="The card's picture.")
    links: tuple[FeedLink, ...] = Field(
        default=(), description="The addresses the item cites, shown as links (its sources)."
    )
    target: FeedTarget | None = Field(
        default=None, description="What the card opens; absent for a card that opens nothing."
    )
    cost: RunCost | None = Field(
        default=None,
        description=(
            "What the platform paid for the read this card shows, where that read is billed "
            "(the weather); absent for LIA's own records and free provider reads."
        ),
    )


class FeedCard(FeedCardDraft):
    """A card of the feed: its draft, dated by when the feed added it."""

    added_at: AwareDatetime = Field(
        description="When an update first met the card: the time it shows."
    )


class FeedKindTotal(BaseModel):
    """How one source answered (ADR-292), with its exact total (ADR-185)."""

    model_config = ConfigDict(frozen=True)

    kind: FeedKind = Field(description="The kind the source produces.")
    status: SourceStatus = Field(description="used, empty, or unavailable (could not read).")
    total: int | None = Field(
        default=None, ge=0, description="Exact count of what the source holds; absent when unread."
    )
    truncated: bool = Field(
        default=False, description="The source holds more than the cards it brought."
    )
    note: SourceNote | None = Field(
        default=None,
        description="Why it has nothing yet, when it can say (being prepared).",
    )


class FeedResponse(BaseModel):
    """The feed as the person sees it now."""

    cards: list[FeedCard] = Field(description="The cards, the most recently added first, mixed.")
    totals: list[FeedKindTotal] = Field(description="How each offered source answered.")
    built_at: AwareDatetime | None = Field(
        description="When the update the cards come from ran; absent when none could run."
    )
    next_refresh_at: AwareDatetime | None = Field(
        description="When the page should ask again; absent when it should wait for the person."
    )
    seen_at: AwareDatetime | None = Field(
        description="When the newest card the person already saw was added: what « new » is newer than."
    )
    refresh_minutes: int = Field(description="The person's interval, in minutes.")
    depth_days: int = Field(description="The person's history depth, in days.")
    cut: bool = Field(description="More cards than one answer carries: the oldest were left out.")
    grounds: dict[FeedKind, FeedGround] = Field(
        description="The ground each kind's cards wear, as the person chose (retroactive)."
    )


class FeedDismissedResponse(BaseModel):
    """The cards the person removed and the sources still hold."""

    cards: list[FeedCard] = Field(description="The removed cards, the most recently added first.")


class FeedEntryRef(BaseModel):
    """One card, named by its kind and its occurrence key."""

    model_config = ConfigDict(extra="forbid")

    kind: FeedKind = Field(description="The card's kind.")
    item_key: str = Field(
        min_length=1, max_length=FEED_ITEM_KEY_MAX_LENGTH, description="The card's occurrence key."
    )


class FeedSeenRequest(BaseModel):
    """The newest card the person saw."""

    model_config = ConfigDict(extra="forbid")

    up_to: AwareDatetime = Field(description="When the newest card the page showed was added.")
