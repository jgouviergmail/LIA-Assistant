"""A card's words, and the cards of LIA's own notifications (ADR-422)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.domains.feature_switches.registry import PlatformCapability
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.sources import initiatives, interests
from src.domains.feed.sources.base import source_context
from src.domains.feed.sources.initiatives import InitiativeSource, initiative_card
from src.domains.feed.sources.interests import InterestSource, interest_card
from src.domains.feed.sources.text import title_and_excerpt
from src.domains.heartbeat.models import HeartbeatNotification
from src.domains.interests.models import InterestNotification
from src.domains.users.models import User

pytestmark = pytest.mark.unit

_AT = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def test_the_first_sentence_is_the_title_and_the_rest_the_excerpt() -> None:
    assert title_and_excerpt("Il pleuvra demain. Prends un parapluie.") == (
        "Il pleuvra demain.",
        "Prends un parapluie.",
    )


def test_the_first_line_wins_over_the_first_sentence() -> None:
    assert title_and_excerpt("**Rappel**\nTon RDV. Est à 10 h.") == (
        "Rappel",
        "Ton RDV. Est à 10 h.",
    )


def test_markup_never_reaches_a_card() -> None:
    title, excerpt = title_and_excerpt("<p>Bonjour <b>toi</b></p><p>Suite</p>")
    assert "<" not in title and (excerpt is None or "<" not in excerpt)


def test_nothing_to_read_gives_an_empty_title() -> None:
    assert title_and_excerpt(None) == ("", None)
    assert title_and_excerpt("   ") == ("", None)


def test_a_long_title_and_a_long_excerpt_are_cut_on_a_word_within_their_bounds() -> None:
    long = " ".join(["parole"] * 200)
    title, excerpt = title_and_excerpt(f"{long}\n{long}")
    assert len(title) <= FEED_TITLE_MAX_CHARS and title.endswith("…")
    assert excerpt is not None and len(excerpt) <= FEED_EXCERPT_MAX_CHARS


def test_an_initiative_s_card_opens_nothing_and_names_its_occurrence() -> None:
    row = HeartbeatNotification(
        id=uuid4(), content="Il pleuvra. Prends un parapluie.", created_at=_AT
    )
    card = initiative_card(row)
    assert (card.kind, card.item_key, card.occurred_at) == (
        FeedKind.INITIATIVE,
        f"hb:{row.id}",
        _AT,
    )
    assert card.target is None


def test_a_card_that_is_all_there_is_to_read_loses_no_word() -> None:
    long_first = "A first sentence " + "that goes on " * 20 + "and ends here."
    text = f"{long_first} Then a second.\n\nA second paragraph, " + "long " * 150 + "to the end."

    title, body = title_and_excerpt(text, keep_whole=True)

    assert len(title) <= FEED_TITLE_MAX_CHARS
    # The first sentence was too long for a title: the whole text follows, from its start.
    assert body is not None and body.startswith("A first sentence")
    assert body.endswith("to the end.") and "\n\nA second paragraph" in body
    assert len(body) > FEED_EXCERPT_MAX_CHARS

    short_title, rest = title_and_excerpt("Short. Then the rest.\n\nMore.", keep_whole=True)
    assert (short_title, rest) == ("Short.", "Then the rest.\n\nMore.")


def test_an_interest_s_card_carries_its_whole_message_and_its_sources_as_links() -> None:
    content = (
        "Night trains are back. Three routes reopen in spring.\n\n"
        "Sources: [rail.example](https://rail.example/a) · [news.example](https://news.example/b)"
    )
    card = interest_card(InterestNotification(id=uuid4(), content=content, created_at=_AT))

    assert (card.title, card.excerpt) == (
        "Night trains are back.",
        "Three routes reopen in spring.",
    )
    assert [(link.label, link.url) for link in card.links] == [
        ("rail.example", "https://rail.example/a"),
        ("news.example", "https://news.example/b"),
    ]


def test_an_interest_written_before_its_words_were_kept_has_an_empty_title() -> None:
    row = InterestNotification(id=uuid4(), content=None, created_at=_AT)
    card = interest_card(row)
    assert (card.item_key, card.title, card.excerpt) == (f"in:{row.id}", "", None)


@pytest.mark.parametrize(
    ("source", "module", "attribute", "capability"),
    [
        (InitiativeSource(), initiatives, "heartbeat_enabled", PlatformCapability.HEARTBEAT),
        (InterestSource(), interests, "interests_enabled", PlatformCapability.INTERESTS),
    ],
)
async def test_a_notification_kind_needs_the_person_s_switch_and_the_instance_s(
    monkeypatch: pytest.MonkeyPatch,
    source: InitiativeSource | InterestSource,
    module: object,
    attribute: str,
    capability: PlatformCapability,
) -> None:
    switched_off: set[PlatformCapability] = set()

    async def enabled(asked: PlatformCapability) -> bool:
        return asked not in switched_off

    monkeypatch.setattr(module, "is_capability_enabled", enabled)
    user = User(id=uuid4(), email="feed@example.test", language="fr", timezone="UTC")
    ctx = source_context(user, FeedPreferences(), _AT)
    setattr(user, attribute, True)
    assert await source.available(ctx) is True
    setattr(user, attribute, False)
    assert await source.available(ctx) is False
    setattr(user, attribute, True)
    switched_off.add(capability)
    assert await source.available(ctx) is False
