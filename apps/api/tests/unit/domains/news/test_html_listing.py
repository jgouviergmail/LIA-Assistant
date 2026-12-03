"""Only a declared list of publications may stand in for a feed."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
CORPUS = Path(__file__).parents[3] / "fixtures" / "news"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("listing.html", ("/report/one", "/report/two")),
        ("semantic-listing.html", ("/noticias/um", "/noticias/dois")),
    ],
)
def test_two_declared_listing_shapes(name: str, expected: tuple[str, str]) -> None:
    """JSON-LD and semantic articles work without a CSS rule per website."""
    from src.domains.news.sources.html_listing import parse_html_listing

    result = parse_html_listing((CORPUS / name).read_bytes(), source_url="https://example.org/news")
    assert result.valid
    assert tuple(item.url for item in result.items) == tuple(
        "https://example.org" + s for s in expected
    )


def test_navigation_is_not_a_listing() -> None:
    """A JS shell or navigation cannot subscribe a whole website by accident."""
    from src.domains.news.sources.html_listing import parse_html_listing

    result = parse_html_listing(
        (CORPUS / "ambiguous.html").read_bytes(), source_url="https://example.org/"
    )
    assert not result.valid and result.reason == "unsupported_listing"


def test_links_outside_source_origin_cannot_extend_the_crawl() -> None:
    """Two unrelated advertisements cannot establish a source's publication list."""
    from src.domains.news.sources.html_listing import parse_html_listing

    body = b'<article><h2><a href="https://foreign.example/one">One</a></h2></article><article><h2><a href="http://127.0.0.1/two">Two</a></h2></article>'
    result = parse_html_listing(body, source_url="https://example.org/")
    assert not result.valid and result.items == ()


def test_http_charset_applies_to_the_html_listing() -> None:
    from src.domains.news.sources.html_listing import parse_html_listing

    page = '<html><body><article><h2><a href="/one">L’été observé</a></h2></article><article><h2><a href="/two">Deuxième été</a></h2></article></body></html>'
    result = parse_html_listing(
        page.encode("cp1252"), source_url="https://example.org", charset="iso-8859-1"
    )
    assert result.valid
    assert result.items[0].title == "L’été observé"


def test_a_truncated_html_tree_cannot_hide_its_missing_articles() -> None:
    from src.domains.news.sources.html_listing import parse_html_listing

    body = (
        (CORPUS / "semantic-listing.html")
        .read_bytes()
        .replace(b"</main>", b"<div>" * 400 + b"Missing articles" + b"</div>" * 400 + b"</main>")
    )
    result = parse_html_listing(body, source_url="https://example.org")
    assert not result.valid and result.reason == "too_complex"


@pytest.mark.parametrize(
    "body",
    [
        b'<script type="application/ld+json">{"@type":"NewsArticle","url":"/one","headline":"\\ud800"}</script>',
        b'<article><h2><a href="/one">Invalid: \xff</a></h2></article><article><h2><a href="/two">Two</a></h2></article>',
    ],
)
def test_invalid_unicode_cannot_publish_listing_evidence(body: bytes) -> None:
    from src.domains.news.sources.html_listing import parse_html_listing

    result = parse_html_listing(body, source_url="https://example.org")
    assert not result.valid and result.reason == "invalid_feed"
