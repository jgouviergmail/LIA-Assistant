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
