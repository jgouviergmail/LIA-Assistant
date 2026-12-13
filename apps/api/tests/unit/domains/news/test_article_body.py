"""The explicit body preparation preserves completeness and reports transport failure honestly."""

from unittest.mock import AsyncMock

import pytest

from src.core.config import settings
from src.core.constants import NEWS_IMAGE_CANDIDATES_MAX
from src.core.exceptions import BaseAPIException
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation import body
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult, fetch_public
from src.infrastructure.web_content.html import ImageCandidate, NewsBlock

pytestmark = pytest.mark.unit


def excerpt() -> NewsStoredContent:
    return NewsStoredContent(
        title="A public report",
        summary="Only the introduction.",
        blocks=(NewsBlock("lead", "paragraph", "Only the introduction."),),
        url="https://example.test/article",
        source_language="en",
        content_kind=NewsContentKind.EXCERPT,
        published_at=None,
        modified_at=None,
        published_raw=None,
        modified_raw=None,
    )


async def test_whole_extracted_body_uses_the_bounded_public_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    words = "The municipality published the complete report on public transport. " * 20
    fetch = AsyncMock(
        spec=fetch_public,
        return_value=FetchResult(
            FetchOutcome.OK,
            "https://example.test/article",
            status=200,
            content=f"<html><body><article><h1>A public report</h1><p>{words}</p></article></body></html>".encode(),
        ),
    )
    monkeypatch.setattr(body, "fetch_public", fetch)
    result = await body.acquire_body(excerpt())
    assert result.content_kind == NewsContentKind.FULL
    assert words.strip() in "\n".join(block.text for block in result.blocks)
    assert fetch.call_args.kwargs["max_bytes"] == settings.news_http_max_bytes
    assert callable(fetch.call_args.kwargs["may_fetch"])


def _page_with_pictures(*sources: str) -> FetchResult:
    words = "The municipality published the complete report on public transport. " * 20
    pictures = "".join(f'<img src="{source}" alt="">' for source in sources)
    return FetchResult(
        FetchOutcome.OK,
        "https://example.test/article",
        status=200,
        content=f"<html><body><article><h1>A report</h1>{pictures}<p>{words}</p></article></body></html>".encode(),
    )


async def test_page_pictures_follow_the_declared_ones_and_never_replace_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    declared = excerpt().model_copy(
        update={"images": (ImageCandidate("https://example.test/declared.jpg", ""),)}
    )
    fetch = AsyncMock(
        spec=fetch_public,
        return_value=_page_with_pictures(
            "https://example.test/hero.jpg", "https://example.test/declared.jpg"
        ),
    )
    monkeypatch.setattr(body, "fetch_public", fetch)
    result = await body.acquire_body(declared)
    assert [image.url for image in result.images] == [
        "https://example.test/declared.jpg",
        "https://example.test/hero.jpg",
    ]
    # A page whose pictures cannot be read (lazy, data: URLs) keeps the declared one.
    fetch.return_value = _page_with_pictures("data:image/gif;base64,R0lGOD")
    assert [image.url for image in (await body.acquire_body(declared)).images] == [
        "https://example.test/declared.jpg"
    ]
    # A feed that declared none takes the page's own picture.
    fetch.return_value = _page_with_pictures("https://example.test/hero.jpg")
    assert [image.url for image in (await body.acquire_body(excerpt())).images] == [
        "https://example.test/hero.jpg"
    ]


async def test_merged_pictures_stay_within_the_candidate_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    declared = excerpt().model_copy(
        update={
            "images": tuple(
                ImageCandidate(f"https://example.test/declared-{index}.jpg", "")
                for index in range(NEWS_IMAGE_CANDIDATES_MAX - 1)
            )
        }
    )
    fetch = AsyncMock(
        spec=fetch_public,
        return_value=_page_with_pictures(
            "https://example.test/page-1.jpg", "https://example.test/page-2.jpg"
        ),
    )
    monkeypatch.setattr(body, "fetch_public", fetch)
    images = (await body.acquire_body(declared)).images
    assert len(images) == NEWS_IMAGE_CANDIDATES_MAX
    assert images[-1].url == "https://example.test/page-1.jpg"


@pytest.mark.parametrize(
    "outcome", [FetchOutcome.BLOCKED, FetchOutcome.TOO_LARGE, FetchOutcome.NETWORK_ERROR, None]
)
async def test_unavailable_body_never_becomes_a_full_article(
    outcome: FetchOutcome | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = AsyncMock(spec=fetch_public)
    if outcome is None:
        fetch.side_effect = TimeoutError
    else:
        fetch.return_value = FetchResult(outcome, "https://example.test/article")
    monkeypatch.setattr(body, "fetch_public", fetch)
    with pytest.raises(BaseAPIException) as caught:
        await body.acquire_body(excerpt())
    assert caught.value.status_code == 409


async def test_no_article_url_preserves_the_explicit_excerpt_without_a_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetch = AsyncMock(spec=fetch_public)
    monkeypatch.setattr(body, "fetch_public", fetch)
    source = excerpt().model_copy(update={"url": None})
    assert await body.acquire_body(source) == source
    fetch.assert_not_called()


def _with_feed_body(text: str, kind: NewsContentKind) -> NewsStoredContent:
    """A revision whose feed carried a body of its own, beside its lead."""
    return excerpt().model_copy(
        update={"blocks": (NewsBlock("feed", "paragraph", text),), "content_kind": kind}
    )


def _page(paragraphs: tuple[str, ...]) -> FetchResult:
    words = "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)
    return FetchResult(
        FetchOutcome.OK,
        "https://example.test/article",
        status=200,
        content=f"<html><body><article><h1>A public report</h1>{words}</article></body></html>".encode(),
    )


WHOLE = tuple(
    f"Paragraph {index} of the complete report on public transport." for index in range(12)
)


async def test_a_body_a_feed_declared_whole_is_still_checked_against_the_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A teaser stored as « full » before 2026-12-13 is replaced by the page's whole article."""
    teaser = _with_feed_body("Paragraph 0 of the complete report on pub...", NewsContentKind.FULL)
    fetch = AsyncMock(spec=fetch_public, return_value=_page(WHOLE))
    monkeypatch.setattr(body, "fetch_public", fetch)
    result = await body.acquire_body(teaser)
    fetch.assert_awaited_once()
    assert result.content_kind == NewsContentKind.FULL
    assert [block.text for block in result.blocks if block.kind == "paragraph"] == list(WHOLE)


async def test_a_page_holding_the_same_article_wins_for_its_structure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A whole feed body is one flattened paragraph: the page's blocks read better."""
    whole_feed = _with_feed_body(" ".join(WHOLE) + " A closing remark.", NewsContentKind.EXCERPT)
    monkeypatch.setattr(
        body, "fetch_public", AsyncMock(spec=fetch_public, return_value=_page(WHOLE))
    )
    result = await body.acquire_body(whole_feed)
    assert result.content_kind == NewsContentKind.FULL
    assert len(result.blocks) > 1


@pytest.mark.parametrize(("ratio", "feed_kept"), [(2.0, True), (20.0, False)])
async def test_a_feed_body_beyond_the_configured_ratio_is_kept_as_the_article(
    monkeypatch: pytest.MonkeyPatch, ratio: float, feed_kept: bool
) -> None:
    """A page whose reading lost most of the text never replaces a longer feed body.

    The feed holds about 16 times the page's visible characters: kept under a ratio of 2, the
    page's structure wins under 20 (`news_feed_body_page_ratio`).
    """
    monkeypatch.setattr(settings, "news_feed_body_page_ratio", ratio)
    whole_feed = _with_feed_body(" ".join(WHOLE * 3), NewsContentKind.EXCERPT)
    monkeypatch.setattr(
        body, "fetch_public", AsyncMock(spec=fetch_public, return_value=_page(WHOLE[:2]))
    )
    result = await body.acquire_body(whole_feed)
    assert result.content_kind == NewsContentKind.FULL
    assert (result.blocks == whole_feed.blocks) is feed_kept


@pytest.mark.parametrize(
    "page",
    [
        FetchResult(FetchOutcome.HTTP_ERROR, "https://example.test/article", status=403),
        FetchResult(
            FetchOutcome.OK,
            "https://example.test/article",
            status=200,
            content=b"<html><body><article><p>One.</p></article><article><p>Two.</p></article></body></html>",
        ),
        None,
    ],
    ids=["refused", "ambiguous", "timeout"],
)
async def test_an_unreadable_page_leaves_the_feed_body_as_an_excerpt(
    page: FetchResult | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The feed's own words stay readable, never as the whole article, never replaced by nothing."""
    declared_whole = _with_feed_body("A teaser of the report...", NewsContentKind.FULL)
    fetch = AsyncMock(spec=fetch_public)
    if page is None:
        fetch.side_effect = TimeoutError
    else:
        fetch.return_value = page
    monkeypatch.setattr(body, "fetch_public", fetch)
    result = await body.acquire_body(declared_whole)
    assert result.content_kind == NewsContentKind.EXCERPT
    assert result.blocks == declared_whole.blocks
