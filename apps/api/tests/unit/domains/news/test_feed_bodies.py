"""What a feed's item says of its article: its words, never its picture's caption, never « whole ».

A feed's body is a teaser as often as it is the article (measured 2026-12-13 on 31 public
feeds: of the items carrying a body, most were a teaser, a beginning or a picture caption), so a
feed never proves completeness: only the publisher's page does (`translation/body.py`).
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.domains.news.contracts import NewsContentKind
from src.domains.news.sources.models import ParsedItem
from src.domains.news.sources.parsing import parse_public_feed

pytestmark = pytest.mark.unit
CORPUS = Path(__file__).parents[3] / "fixtures" / "news"
FETCHED = datetime(2026, 12, 1, tzinfo=UTC)
SOURCE = "https://example.org/feed"


def _items(name: str) -> dict[str, ParsedItem]:
    feed = parse_public_feed((CORPUS / name).read_bytes(), source_url=SOURCE, fetched_at=FETCHED)
    assert feed.valid
    return {item.identity: item for item in feed.items}


@pytest.mark.parametrize(
    ("fixture", "identity", "fingerprint"),
    [
        (
            "corrections.atom",
            "urn:science:42",
            "67525fb5a8eae21b1af90efc7ec86c33504a15ce15ea8eb1fd728754495b7275",
        ),
        (
            "japanese.json",
            "article-1",
            "21cd9c83c203c2a02195a6083998919211322f1b352400195bc945e90119c01d",
        ),
        (
            "japanese.json",
            "excerpt-only",
            "82debf04bc61e6677d1c6315560ecbbdbf580bf561834b81ae281d11cd56f28a",
        ),
        (
            "teaser.atom",
            "tag:example.org,2004:2/42",
            "4d7c1633cfbe0c848c32d1062fafcbeab75c10bc7b19f24b300acbadc9d42ef2",
        ),
        (
            "captions.rss",
            "caption-after-body",
            "67124098ea67e7f9b35862a0c68f4e82944a85ef83c7a3f06bdd0557f223b36d",
        ),
    ],
)
def test_a_reading_rule_never_becomes_a_publisher_revision(
    fixture: str, identity: str, fingerprint: str
) -> None:
    """Unchanged evidence keeps its fingerprint: a new hash is a new revision for every reader.

    A new revision marks an article read as « updated », judges its categories again and
    prepares its title again, at a cost: only a change of the publisher's words may cause one.
    The values were recorded before the completeness and caption rules changed.
    """
    assert _items(fixture)[identity].content_hash == fingerprint


def test_a_feed_body_is_an_excerpt_until_the_page_proves_the_whole() -> None:
    """Atom content, RSS content:encoded and JSON Feed content_html prove no completeness."""
    teaser = _items("teaser.atom")["tag:example.org,2004:2/42"]
    assert teaser.content.endswith("re...")
    assert teaser.content_kind == NewsContentKind.EXCERPT
    assert _items("corrections.atom")["urn:science:42"].content_kind == NewsContentKind.EXCERPT
    assert {item.content_kind for item in _items("japanese.json").values()} == {
        NewsContentKind.EXCERPT
    }
    assert _items("captions.rss")["caption-after-body"].content_kind == NewsContentKind.EXCERPT


def test_an_item_without_words_stays_unavailable() -> None:
    xml = (
        b'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>'
        b"<item><guid>only-a-title</guid><title>A title alone</title>"
        b"<link>https://example.org/a</link></item></channel></rss>"
    )
    item = parse_public_feed(xml, source_url=SOURCE, fetched_at=FETCHED).items[0]
    assert item.content_kind == NewsContentKind.UNAVAILABLE


def test_a_picture_caption_is_never_the_article_body() -> None:
    """feedparser reads a Media RSS description as a second description: never article text."""
    items = _items("captions.rss")
    after_lead = items["caption-after-lead"]
    assert after_lead.content == ""
    assert after_lead.summary.startswith("Le conseil municipal")
    assert after_lead.content_kind == NewsContentKind.EXCERPT
    assert items["caption-in-group"].content == ""
    before_body = items["caption-before-body"]
    assert before_body.content == (
        "Le prolongement de la ligne est mis en service ce matin. "
        "Il dessert quatre nouvelles stations."
    )


def test_a_picture_caption_is_never_the_article_lead() -> None:
    """An item that declares no lead has none: its picture's caption does not stand for one."""
    alone = _items("captions.rss")["caption-alone"]
    assert alone.summary == ""
    assert alone.content == ""
    assert alone.content_kind == NewsContentKind.UNAVAILABLE


def test_a_lead_the_caption_repeats_is_kept() -> None:
    """The publisher's own lead survives even when its picture says the same words."""
    twin = _items("captions.rss")["caption-same-as-lead"]
    assert twin.summary == "Le pont est fermé deux jours pour une inspection."
    assert twin.content == ""


def test_a_caption_after_the_body_never_shows_the_lead_markup() -> None:
    """The caption's plain-text type must not decide how an HTML lead is read."""
    lead = _items("captions.rss")["caption-after-body-html-lead"]
    assert lead.summary == "Le stade gagne huit mille places."
    assert lead.content == "Les travaux d'agrandissement du stade sont terminés."
