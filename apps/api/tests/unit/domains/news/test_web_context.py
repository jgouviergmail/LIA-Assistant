"""An explanation's public research: bounded, attributed, and never read as a silent success."""

import asyncio
from collections.abc import Iterable, Sequence
from uuid import uuid4

import pytest

from src.core.constants import (
    BRAVE_SEARCH_MAX_QUERY_CHARS,
    BRAVE_SEARCH_MAX_QUERY_WORDS,
    NEWS_AI_WEB_EXCERPT_MAX_CHARS,
    NEWS_AI_WEB_SOURCES_MAX,
    NEWS_AI_WEB_SOURCES_PER_ANGLE,
)
from src.core.i18n_news_research import NEWS_RESEARCH_ANGLES, NewsResearchAngle, research_words
from src.domains.connectors.instance_search import WebLink
from src.domains.news.ai import web_context
from src.domains.news.ai.evidence import site_of
from src.domains.news.ai.schemas import (
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsEvidence,
    NewsEvidenceArticle,
    NewsWebContext,
)
from src.domains.news.ai.web_context import (
    NewsWebReading,
    file_web_reading,
    read_web_context,
    search_query,
    web_sources,
)
from src.domains.news.consultations import NEWS_MANUAL_SURFACE, news_run_id
from src.domains.news.translation.schemas import NewsContentRef
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

TITLE = "La banque centrale maintient son taux et abaisse sa prévision de croissance"


def snapshot(title: str = TITLE, site: str | None = None) -> NewsAssistSnapshot:
    article = NewsEvidenceArticle(
        id=1,
        ref=NewsContentRef(saved_id=uuid4()),
        title=title,
        source_label="Revue économique",
        published_at=None,
        scope="full",
        blocks=(NewsBlock("body", "paragraph", "Le comité a voté à l'unanimité."),),
        site=site,
    )
    return NewsAssistSnapshot(
        action=NewsAssistKind.EXPLAIN,
        evidence=NewsEvidence(language="fr", documents=(article,), total=1),
        preferences_version=0,
    )


def link(number: int, *, url: str | None = None, snippet: str = "Un extrait.") -> WebLink:
    return WebLink(f"Page {number}", url or f"https://site{number}.example/a", snippet, "")


def covered(links: Sequence[WebLink]) -> list[tuple[NewsResearchAngle, Sequence[WebLink]]]:
    """What one search of the title alone returned."""
    return [("coverage", links)]


#: The four searches of a French title, in the order they run (analysis since 2026-12-05).
QUERIES = [
    f"{TITLE} {words}".strip()
    for words in (
        "",
        "contexte explications",
        "décryptage enjeux analyse",
        "analyse perspectives scénarios",
    )
]


class TestASite:
    @pytest.mark.parametrize(
        ("address", "site"),
        [
            ("https://www.Journal.example/a?b=c", "journal.example"),
            ("http://amp.journal.example", "amp.journal.example"),
            ("https://[::1", None),
            ("/relative", None),
            ("", None),
            (None, None),
        ],
    )
    def test_is_a_host_as_a_reader_names_it(self, address: str | None, site: str | None) -> None:
        assert site_of(address) == site


class TestTheQuery:
    def test_is_the_title_the_reader_sees(self) -> None:
        assert search_query(f"  {TITLE}  ") == TITLE

    def test_holds_within_the_bounds_every_search_service_takes(self) -> None:
        query = search_query(" ".join(["mot"] * 400))
        assert query is not None
        assert len(query.split()) <= BRAVE_SEARCH_MAX_QUERY_WORDS
        assert len(search_query("x" * 5000) or "") <= BRAVE_SEARCH_MAX_QUERY_CHARS

    @pytest.mark.parametrize("title", ["", "   ", "\n\t"])
    def test_a_title_with_no_word_searches_nothing(self, title: str) -> None:
        assert search_query(title) is None
        # An angle's words alone search nothing either: they qualify a title, never replace it.
        assert search_query(title, "contexte explications") is None

    def test_an_angle_adds_its_words_after_the_title(self) -> None:
        assert search_query(TITLE, "contexte explications") == f"{TITLE} contexte explications"

    def test_a_long_title_gives_way_to_the_angle_s_words(self) -> None:
        words = "analyse perspectives scénarios"
        query = search_query(" ".join(["mot"] * 400), words)
        assert query is not None and query.endswith(f" {words}")
        assert len(query.split()) <= BRAVE_SEARCH_MAX_QUERY_WORDS
        long = search_query("x" * 5000, words)
        assert long is not None and long.endswith(f" {words}")
        assert len(long) <= BRAVE_SEARCH_MAX_QUERY_CHARS


class TestTheAngles:
    def test_the_title_alone_searches_what_others_report(self) -> None:
        assert NEWS_RESEARCH_ANGLES[0] == "coverage"
        assert research_words("coverage", "fr") == ""

    @pytest.mark.parametrize("language", ["fr", "en", "es", "de", "it", "zh-CN"])
    def test_every_other_angle_has_words_in_each_language(self, language: str) -> None:
        words = {research_words(angle, language) for angle in NEWS_RESEARCH_ANGLES[1:]}
        assert len(words) == len(NEWS_RESEARCH_ANGLES) - 1 and all(words)

    def test_a_frontend_spelling_reads_the_same_words(self) -> None:
        assert research_words("background", "zh") == research_words("background", "zh-CN")


class TestThePagesKept:
    def test_are_numbered_after_the_articles_in_the_search_s_order(self) -> None:
        sources = web_sources(covered([link(1), link(2)]), first_number=2)
        assert [(source.id, source.title, source.site) for source in sources] == [
            (2, "Page 1", "site1.example"),
            (3, "Page 2", "site2.example"),
        ]
        assert [block.id for block in sources[0].blocks] == ["web_title", "web_excerpt"]

    def test_never_exceed_the_published_bound_nor_repeat_an_address(self) -> None:
        many = [link(number) for number in range(1, 20)]
        # One angle keeps its best pages, and no more: the others have theirs to bring.
        assert len(web_sources(covered(many), first_number=2)) == NEWS_AI_WEB_SOURCES_PER_ANGLE
        every = [
            (angle, [link(100 * index + number) for number in range(1, 20)])
            for index, angle in enumerate(NEWS_RESEARCH_ANGLES)
        ]
        kept = web_sources(every, first_number=2)
        assert len(kept) == NEWS_AI_WEB_SOURCES_MAX
        assert [source.id for source in kept] == list(range(2, 2 + NEWS_AI_WEB_SOURCES_MAX))
        twice = web_sources(covered([link(1), link(1), link(2)]), first_number=2)
        assert [source.url for source in twice] == [
            "https://site1.example/a",
            "https://site2.example/a",
        ]
        assert [source.id for source in twice] == [2, 3]

    @pytest.mark.parametrize(
        "url",
        [
            "ftp://site.example/file",
            "javascript:alert(1)",
            "https://user:secret@site.example/a",
            "https:///nohost",
            "not a url",
        ],
    )
    def test_leave_out_an_address_no_browser_may_open_safely(self, url: str) -> None:
        kept = web_sources(covered([link(1, url=url), link(2)]), first_number=2)
        assert [source.title for source in kept] == ["Page 2"]
        # The one kept takes the first number: nothing is numbered around a hole.
        assert kept[0].id == 2

    def test_hold_plain_bounded_words_and_no_markup(self) -> None:
        marked = WebLink(
            "<b>Un titre</b>",
            "https://www.site.example/a",
            "<p>" + "mot " * 1000 + "</p>",
            "",
        )
        (source,) = web_sources(covered([marked]), first_number=2)
        assert source.title == "Un titre"
        assert source.site == "site.example"
        excerpt = source.blocks[1].text
        assert "<" not in excerpt and len(excerpt) <= NEWS_AI_WEB_EXCERPT_MAX_CHARS

    def test_set_aside_the_article_s_own_publisher_and_its_sub_sites(self) -> None:
        # An article is not its own context: the search of its title finds it first.
        links = [
            link(1, url="https://www.Journal.example/politique/article"),
            link(2, url="https://amp.journal.example/politique/article"),
            link(3, url="https://autrejournal.example/analyse"),
            link(4, url="https://notjournal.example/x"),
        ]
        kept = web_sources(covered(links), first_number=2, own_site="journal.example")
        assert [(source.id, source.site) for source in kept] == [
            (2, "autrejournal.example"),
            (3, "notjournal.example"),
        ]
        # A publisher nobody named sets nothing aside (the angle's own bound still holds).
        assert [source.site for source in web_sources(covered(links), first_number=2)] == [
            "journal.example",
            "amp.journal.example",
            "autrejournal.example",
        ]

    def test_a_page_with_no_excerpt_keeps_its_title_alone(self) -> None:
        (source,) = web_sources(covered([link(1, snippet="")]), first_number=2)
        assert [block.id for block in source.blocks] == ["web_title"]

    def test_each_page_says_the_angle_it_was_searched_for(self) -> None:
        found: list[tuple[NewsResearchAngle, Sequence[WebLink]]] = [
            ("coverage", [link(1), link(2)]),
            ("background", [link(3)]),
            ("outlook", [link(4)]),
        ]
        kept = web_sources(found, first_number=2)
        assert [(source.id, source.angle) for source in kept] == [
            (2, "coverage"),
            (3, "coverage"),
            (4, "background"),
            (5, "outlook"),
        ]

    def test_a_page_two_angles_found_is_kept_once_under_the_first(self) -> None:
        found: list[tuple[NewsResearchAngle, Sequence[WebLink]]] = [
            ("coverage", [link(1)]),
            ("background", [link(1), link(2)]),
        ]
        kept = web_sources(found, first_number=2)
        assert [(source.url, source.angle) for source in kept] == [
            ("https://site1.example/a", "coverage"),
            ("https://site2.example/a", "background"),
        ]


class TestTheReading:
    async def test_no_search_offered_is_said_disabled_and_searches_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offer(_owner: object) -> tuple[None, None]:
            return None, None

        async def links(*_args: object) -> list[WebLink]:
            raise AssertionError("no search may be made")

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        reading = await read_web_context(snapshot(), owner=uuid4(), language="fr")
        assert reading.context == NewsWebContext(status="disabled")
        assert reading.failed is False and reading.duration_ms == 0

    async def test_the_search_sets_aside_the_pages_of_the_article_s_publisher(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offer(_owner: object) -> tuple[str, None]:
            return "searxng", None

        async def links(*_args: object) -> list[WebLink]:
            return [link(1, url="https://revue.example/article"), link(2)]

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        reading = await read_web_context(
            snapshot(site="revue.example"), owner=uuid4(), language="fr"
        )
        assert [(source.id, source.site) for source in reading.context.sources] == [
            (2, "site2.example")
        ]

    async def test_pages_found_travel_with_their_query_and_instant(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[tuple[str, str, str | None]] = []

        async def offer(_owner: object) -> tuple[str, str]:
            return "brave", "the-key"

        async def links(
            _owner: object, language: str, query: str, provider: str, key: str | None
        ) -> list[WebLink]:
            asked.append((language, query, key))
            assert provider == "brave"
            return [link(1), link(2)]

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        reading = await read_web_context(snapshot(), owner=uuid4(), language="fr")
        # One search per angle, one after the other, in the reader's language.
        assert asked == [("fr", query, "the-key") for query in QUERIES]
        assert reading.context.status == "used" and reading.context.provider == "brave"
        assert reading.context.query == TITLE and reading.context.queries == tuple(QUERIES)
        assert reading.context.searched_at is not None
        # The article is number 1: the pages follow it; found again by the next angles, they
        # are kept once.
        assert [(source.id, source.angle) for source in reading.context.sources] == [
            (2, "coverage"),
            (3, "coverage"),
        ]
        assert reading.failed is False

    async def test_an_angle_that_fails_leaves_the_others_their_pages(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offer(_owner: object) -> tuple[str, None]:
            return "searxng", None

        async def links(
            _owner: object, _language: str, query: str, *_rest: object
        ) -> list[WebLink]:
            if query == QUERIES[0]:
                raise ConnectionError("the service did not answer")
            return [link(QUERIES.index(query))]

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        reading = await read_web_context(snapshot(), owner=uuid4(), language="fr")
        assert reading.context.status == "used" and reading.failed is False
        assert [(source.id, source.angle) for source in reading.context.sources] == [
            (2, "background"),
            (3, "analysis"),
            (4, "outlook"),
        ]
        # Every search asked is said, the failed one included.
        assert reading.context.queries == tuple(QUERIES)

    async def test_the_wait_is_one_for_all_angles_and_keeps_what_answered_in_time(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offer(_owner: object) -> tuple[str, None]:
            return "searxng", None

        async def links(
            _owner: object, _language: str, query: str, *_rest: object
        ) -> list[WebLink]:
            if query != QUERIES[0]:
                await asyncio.sleep(30)
            return [link(1)]

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        monkeypatch.setattr(web_context, "NEWS_AI_WEB_SEARCH_SECONDS", 0.05)
        reading = await read_web_context(snapshot(), owner=uuid4(), language="fr")
        assert reading.context.status == "used" and reading.failed is False
        assert [source.angle for source in reading.context.sources] == ["coverage"]

    async def test_a_search_that_found_nothing_is_empty_not_failed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offer(_owner: object) -> tuple[str, None]:
            return "searxng", None

        async def links(*_args: object) -> list[WebLink]:
            return []

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        reading = await read_web_context(snapshot(), owner=uuid4(), language="fr")
        assert reading.context.status == "empty" and reading.context.provider == "searxng"
        assert reading.context.sources == () and reading.failed is False

    async def test_a_search_that_failed_is_unavailable_and_never_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offer(_owner: object) -> tuple[str, None]:
            return "searxng", None

        async def links(*_args: object) -> list[WebLink]:
            raise TimeoutError("the service did not answer")

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        reading = await read_web_context(snapshot(), owner=uuid4(), language="fr")
        # No angle answered: « could not look », never « found nothing ».
        assert reading.context.status == "unavailable"
        assert reading.context.query == TITLE and reading.context.sources == ()
        assert reading.context.queries == tuple(QUERIES)
        assert reading.failed is True

    async def test_an_article_with_no_title_searches_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offer(_owner: object) -> tuple[str, None]:
            return "searxng", None

        async def links(*_args: object) -> list[WebLink]:
            raise AssertionError("nothing to search")

        monkeypatch.setattr(web_context, "_offer", offer)
        monkeypatch.setattr(web_context, "_links", links)
        reading = await read_web_context(snapshot(title="   "), owner=uuid4(), language="fr")
        assert reading.context.status == "empty" and reading.context.query is None


class TestTheConsultationFiled:
    @pytest.fixture
    def filed(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []

        def record(
            *,
            surface: str,
            user_id: object,
            opened: Iterable[str],
            failed: Iterable[str] = (),
            duration_ms: int,
            run_id: str | None = None,
        ) -> None:
            rows.append(
                {
                    "surface": surface,
                    "user_id": user_id,
                    "run_id": run_id,
                    "opened": list(opened),
                    "failed": list(failed),
                    "duration_ms": duration_ms,
                }
            )

        monkeypatch.setattr(web_context, "record_surface_consultations", record)
        return rows

    async def test_a_search_made_is_filed_under_the_act_s_run(
        self, filed: list[dict[str, object]]
    ) -> None:
        owner, job = uuid4(), uuid4()
        reading = NewsWebReading(
            NewsWebContext(status="empty", provider="searxng", query=TITLE), duration_ms=42
        )
        await file_web_reading(reading, owner=owner, run_id=news_run_id(job))
        assert filed == [
            {
                "surface": NEWS_MANUAL_SURFACE,
                "user_id": owner,
                "run_id": f"news:{job}",
                "opened": ["searxng"],
                "failed": [],
                "duration_ms": 42,
            }
        ]

    async def test_a_search_that_failed_is_filed_as_failed(
        self, filed: list[dict[str, object]]
    ) -> None:
        reading = NewsWebReading(
            NewsWebContext(status="unavailable", provider="brave", query=TITLE), failed=True
        )
        await file_web_reading(reading, owner=uuid4(), run_id="news:x")
        assert filed[0]["opened"] == ["brave"] and filed[0]["failed"] == ["brave"]

    @pytest.mark.parametrize(
        "context",
        [
            NewsWebContext(status="disabled"),
            # A provider was offered, the article had no word to search: nothing was opened.
            NewsWebContext(status="empty", provider="searxng"),
        ],
    )
    async def test_a_search_that_was_not_made_files_nothing(
        self, filed: list[dict[str, object]], context: NewsWebContext
    ) -> None:
        await file_web_reading(NewsWebReading(context), owner=uuid4(), run_id="news:x")
        assert filed == []
