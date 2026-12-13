"""Article evidence is complete, safe text with stable block references."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
CORPUS = Path(__file__).parents[3] / "fixtures" / "news"


def test_article_blocks_keep_every_visible_fact_in_order() -> None:
    """Layout chrome and executable markup are not article evidence."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    result = extract_article_blocks(
        (CORPUS / "article.html").read_bytes(), charset=None, limits=ExtractionLimits()
    )
    assert result.complete
    assert [block.text for block in result.blocks] == [
        "Observations",
        "Researchers reported 12 observations, not 20.",
        "Uncertainty",
        "The result remains uncertain.",
        "Ada said: “More measurements are needed.”",
        "First sample: 東京.",
        "Second sample: São Paulo.",
        "The observatory, June 2026.",
    ]
    assert [block.kind for block in result.blocks] == [
        "heading",
        "paragraph",
        "heading",
        "paragraph",
        "quote",
        "list_item",
        "list_item",
        "caption",
    ]
    assert len({block.id for block in result.blocks}) == len(result.blocks)


def test_long_article_is_never_silently_truncated() -> None:
    """A 24,000-character article exceeds Radio's bound and remains whole in News."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    text = "Une observation complète. " * 1000
    body = f"<article><p>{text}</p></article>".encode()
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert result.complete
    assert result.blocks[0].text == text.strip()
    refused = extract_article_blocks(
        body, charset=None, limits=ExtractionLimits(max_text_bytes=100)
    )
    assert not refused.complete and refused.reason == "too_large"
    assert refused.blocks == ()


def test_repeated_paragraphs_have_distinct_stable_ids() -> None:
    """Citations cannot collapse two occurrences of identical words."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = b"<article><p>Same words.</p><p>Same words.</p></article>"
    first = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    second = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert first == second
    assert len(first.blocks) == 2
    assert first.blocks[0].id != first.blocks[1].id


def test_unwrapped_words_and_inline_punctuation_are_not_lost() -> None:
    """Block extraction covers stray article text and preserves inline word boundaries."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = b"<article>Lead.<p>A <strong>careful</strong>, uncertain result.</p>Tail.</article>"
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert result.complete
    assert [block.text for block in result.blocks] == [
        "Lead.",
        "A careful, uncertain result.",
        "Tail.",
    ]


def test_words_a_container_sets_inline_stay_one_paragraph() -> None:
    """A publisher's text set in a <div>, its links and emphasis inside, is one paragraph.

    Cut at each link, the reader showed a sentence in five pieces, a translation unit lost its
    sentence, and a quotation spanning a link could no longer be located in its source.
    """
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = (
        b'<article><h1>Title</h1><div class="body">The government <a href="/x">announced'
        b"</a> a <strong>major</strong> reform this morning.<br>Second line.</div>"
        b"<section>Opening <em>words</em>.<p>A paragraph.</p>Closing words.</section></article>"
    )
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert result.complete
    assert [(block.kind, block.text) for block in result.blocks] == [
        ("heading", "Title"),
        ("paragraph", "The government announced a major reform this morning."),
        ("paragraph", "Second line."),
        ("paragraph", "Opening words."),
        ("paragraph", "A paragraph."),
        ("paragraph", "Closing words."),
    ]


def test_a_block_inside_an_inline_element_is_never_merged_into_its_neighbours() -> None:
    """A whole paragraph wrapped in a link stays a paragraph of its own."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = b'<article><div>Before <a href="/y"><p>Linked paragraph.</p></a> after.</div></article>'
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert [block.text for block in result.blocks] == ["Before", "Linked paragraph.", "after."]


def test_nested_list_preserves_every_word_once() -> None:
    """A heading and nested list cannot either duplicate or discard evidence."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = b"<article><h2>Scope</h2><ul><li>A<ul><li>B</li></ul>C</li></ul></article>"
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert result.complete
    assert " ".join(block.text for block in result.blocks) == "Scope A B C"


def test_image_candidates_are_references_never_remote_embeds() -> None:
    """Only a bounded public candidate can later ask the media proxy for admission."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = b'<article><p>Evidence.</p><img src="/image.jpg" alt="The observatory"><img src="http://127.0.0.1/private"><img src="data:image/png;base64,abc"><img src="https://u:pass@example.org/a"></article>'
    result = extract_article_blocks(
        body, charset=None, limits=ExtractionLimits(), source_url="https://example.org/article"
    )
    assert [image.url for image in result.images] == ["https://example.org/image.jpg"]
    assert result.images[0].alt == "The observatory"


def test_deep_html_never_publishes_a_silently_discarded_tail() -> None:
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = b"<article><p>Lead.</p>" + b"<div>" * 400 + b"Tail" + b"</div>" * 400 + b"</article>"
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert not result.complete and result.blocks == ()


def test_readability_fallback_keeps_a_real_paragraph_without_article_markup() -> None:
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    words = (
        "Researchers observed a distant star, measured its spectrum, and published the results. "
        * 20
    )
    body = f"<html><head><title>Star observations</title></head><body><main><div><h1>Star observations</h1><p>{words}</p></div></main></body></html>".encode()
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert result.complete
    assert any(block.text == words.strip() for block in result.blocks)


def test_publisher_declared_paywall_is_not_a_complete_body() -> None:
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    body = b'<html><head><script type="application/ld+json">{"@type":"NewsArticle","isAccessibleForFree":false}</script></head><body><article><p>An introductory paragraph.</p><p>Subscribe to continue.</p></article></body></html>'
    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert not result.complete and result.reason == "restricted"
    assert result.blocks == ()


@pytest.mark.parametrize("charset", [None, "utf-8", "unknown-encoding"])
def test_lossy_decoding_cannot_publish_complete_evidence(charset: str | None) -> None:
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    result = extract_article_blocks(
        b"<article><p>Result: \xff.</p></article>", charset=charset, limits=ExtractionLimits()
    )
    assert not result.complete and result.reason == "invalid_encoding"
    assert result.blocks == ()


@pytest.mark.parametrize(
    ("body", "charset", "expected"),
    [
        ("<article><p>Literal: \ufffd.</p></article>".encode(), None, "Literal: \ufffd."),
        (b"<article><p>Result: \x80.</p></article>", "iso-8859-1", "Result: \u20ac."),
    ],
)
def test_valid_non_ascii_decoding_is_lossless(
    body: bytes, charset: str | None, expected: str
) -> None:
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    result = extract_article_blocks(body, charset=charset, limits=ExtractionLimits())
    assert result.complete and result.blocks[0].text == expected


_REPORT = "".join(
    f"<p>Paragraph {index} of the council's complete report on the new tram line.</p>"
    for index in range(8)
)
_TEASERS = "".join(
    f'<article class="card"><a href="/{index}"><h3>Another story {index}</h3></a>'
    f"<span>2 hours ago</span></article>"
    for index in range(9)
)


def _extract(html: str) -> object:
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    return extract_article_blocks(html.encode(), charset=None, limits=ExtractionLimits())


def test_the_article_holding_most_paragraphs_is_the_page_article() -> None:
    """A list of teaser cards is an <article> too: it never makes the page ambiguous."""
    result = _extract(
        f"<html><body><main><article><h1>Tram line extended</h1>{_REPORT}</article></main>"
        f'<section class="most-read"><article>{_TEASERS}</article></section></body></html>'
    )
    assert result.complete
    assert result.blocks[0].text == "Tram line extended"
    assert sum(1 for block in result.blocks if block.kind == "paragraph") == 8


def test_without_a_majority_the_one_article_holding_the_title_is_chosen() -> None:
    """Teasers with paragraphs of their own can outweigh the article; its title designates it."""
    teasers = "".join(
        f"<article><h2>Related {index}</h2><p>{'A long related summary sentence. ' * 4}</p></article>"
        for index in range(6)
    )
    result = _extract(
        "<html><body><article><h1>Tram line extended</h1>"
        "<p>The council extended the line.</p><p>Four stations open.</p></article>"
        f"{teasers}</body></html>"
    )
    assert result.complete
    assert [block.text for block in result.blocks] == [
        "Tram line extended",
        "The council extended the line.",
        "Four stations open.",
    ]


def test_articles_whose_structure_designates_none_are_refused() -> None:
    result = _extract(
        "<html><body><h1>Two stories</h1>"
        "<article><p>The first story has words.</p></article>"
        "<article><p>The other story has words.</p></article></body></html>"
    )
    assert not result.complete and result.reason == "ambiguous_article"
    assert result.blocks == ()


def test_a_lone_side_article_is_never_taken_for_the_page() -> None:
    """A live page: its only <article> is a side card; its text stands elsewhere."""
    result = _extract(
        "<html><body><main><section><h1>Live: the council session</h1></section>"
        f'<div class="live">{_REPORT}</div>'
        "<aside><article><p>Context card.</p></article></aside></main></body></html>"
    )
    assert not result.complete and result.reason == "ambiguous_article"


def test_a_lone_article_beside_its_title_header_is_the_page() -> None:
    """A publisher may set the title in a header next to the article that holds the text."""
    result = _extract(
        "<html><body><main><header><h1>Tram line extended</h1></header>"
        f"<article>{_REPORT}</article><p>Newsletter: subscribe.</p></main></body></html>"
    )
    assert result.complete
    assert sum(1 for block in result.blocks if block.kind == "paragraph") == 8


def test_a_lone_article_of_a_page_without_paragraphs_is_kept() -> None:
    result = _extract(
        "<html><body><article><h2>Scope</h2><ul><li>One</li><li>Two</li></ul></article></body></html>"
    )
    assert result.complete
    assert " ".join(block.text for block in result.blocks) == "Scope One Two"


@pytest.mark.parametrize("body", [b"", b"<main>Consent required</main>", b"<script>run()</script>"])
def test_non_article_is_explicitly_unavailable(body: bytes) -> None:
    """A consent shell is not a complete article containing zero words."""
    from src.infrastructure.web_content.html import ExtractionLimits, extract_article_blocks

    result = extract_article_blocks(body, charset=None, limits=ExtractionLimits())
    assert not result.complete and result.reason == "no_article"
    assert result.blocks == ()
