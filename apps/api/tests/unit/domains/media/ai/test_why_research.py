"""« Why watch it » reads specialised sites and TMDB's makers (owner request 2026-12-05).

What must hold: only declared specialised sites are kept, an angle at a time, an address once;
a page hands the model its paragraphs, never its headings; the searches name the work by its
title and year, the career by its director; a maker's other works are TMDB's, the most noted,
the latest first, the work itself left out, with their exact total; the research never raises.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any
from uuid import uuid4

import pytest

from src.core.constants import (
    MEDIA_AI_WHY_CAREER_WORKS_MAX,
    MEDIA_AI_WHY_PAGES_MAX,
    MEDIA_AI_WHY_PAGES_PER_ANGLE,
)
from src.domains.connectors.instance_search import WebLink
from src.domains.media.ai import why_research
from src.domains.media.ai.why_people import CareerPerson, career_from
from src.domains.media.ai.why_research import (
    WhySubject,
    kept_results,
    numbered_pages,
    page_text,
    queries_for,
    research_work,
)
from src.domains.media.ai.why_sites import WHY_SITES, WhySiteKind, site_of
from src.domains.media.people import page_from, works_of
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit


def _link(url: str, title: str = "A review", excerpt: str = "An excerpt.") -> WebLink:
    return WebLink(title, url, excerpt, "")


class TestTheDeclaredSites:
    def test_every_kind_is_declared_and_a_path_prefix_holds(self) -> None:
        assert {site.kind for site in WHY_SITES} == set(WhySiteKind)
        site = site_of("https://www.lemonde.fr/cinema/article/2026/12/05/a-review.html")
        assert site is not None and site.key == "lemonde"
        # The same host outside the declared path is not a specialised page, nor a path that
        # only begins with the same letters.
        assert site_of("https://www.lemonde.fr/politique/article.html") is None
        assert site_of("https://www.lemonde.fr/cinemascope/article.html") is None
        assert site_of("https://www.lemonde.fr/cinema") is not None

    def test_a_sub_site_belongs_to_its_site_and_a_look_alike_does_not(self) -> None:
        douban = site_of("https://movie.douban.com/subject/1292000/")
        assert douban is not None and douban.key == "douban"
        assert site_of("https://fr.wikipedia.org/wiki/Fight_Club") is not None
        assert site_of("https://notwikipedia.org/wiki/Fight_Club") is None


class TestTheSearches:
    def test_a_work_is_searched_by_its_title_and_year_its_career_by_its_director(self) -> None:
        queries = dict(queries_for(WhySubject("Fight Club", 1999, ("David Fincher",)), "fr"))

        assert queries["reception"] == "Fight Club 1999 critique avis presse"
        assert queries["anecdotes"] == "Fight Club 1999 anecdotes tournage secrets"
        assert queries["director"] == "David Fincher réalisateur carrière filmographie"

    def test_no_director_no_career_search(self) -> None:
        queries = dict(queries_for(WhySubject("Le Musée", None), "en"))

        assert set(queries) == {"reception", "anecdotes"}
        assert queries["reception"] == "Le Musée review critics"


class TestWhatIsKept:
    def test_only_declared_sites_an_angle_at_a_time_an_address_once(self) -> None:
        reviews = [_link(f"https://www.telerama.fr/cinema/{index}") for index in range(5)]
        found: list[tuple[Any, list[WebLink]]] = [
            ("reception", [_link("https://example.org/blog"), *reviews]),
            # The same address again under another angle is kept once.
            ("anecdotes", [reviews[0], _link("https://www.allocine.fr/film/secrets")]),
        ]

        kept = kept_results(found)

        assert [result.angle for result in kept].count("reception") == MEDIA_AI_WHY_PAGES_PER_ANGLE
        assert all(result.site.key in {"telerama", "allocine"} for result in kept)
        assert [result.url for result in kept if result.angle == "anecdotes"] == [
            "https://www.allocine.fr/film/secrets"
        ]

    def test_the_whole_is_bounded(self) -> None:
        found: list[tuple[Any, list[WebLink]]] = [
            (angle, [_link(f"https://www.imdb.com/{angle}/{index}") for index in range(9)])
            for angle in ("reception", "anecdotes", "director")
        ]

        assert len(kept_results(found)) <= MEDIA_AI_WHY_PAGES_MAX

    def test_a_page_hands_its_paragraphs_never_its_headings(self) -> None:
        blocks = [
            NewsBlock("a", "heading", "Critique"),
            NewsBlock("b", "paragraph", "Un film   culte."),
            NewsBlock("c", "caption", "Une légende."),
            NewsBlock("d", "quote", "« Inoubliable »"),
        ]

        assert page_text(blocks) == "Un film culte. « Inoubliable »"

    def test_a_page_unread_keeps_what_the_search_showed_of_it(self) -> None:
        kept = kept_results(
            [("reception", [_link("https://www.telerama.fr/x", excerpt="Brillant.")])]
        )

        [page] = numbered_pages(kept, {})

        assert page.read == "excerpt" and page.text == "Brillant." and page.number == 1


class TestTheResearchNeverRaises:
    async def test_no_search_offered_is_disabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def offered(owner: Any) -> tuple[None, None]:
            return None, None

        monkeypatch.setattr(why_research, "offered_public_search", offered)

        research = await research_work(WhySubject("Fight Club", 1999), owner=uuid4(), language="fr")

        assert research.status == "disabled" and research.pages == ()

    async def test_searches_that_all_fail_are_unavailable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offered(owner: Any) -> tuple[str, str]:
            return "brave", "key"

        async def failing(*asked: Any, **named: Any) -> list[WebLink]:
            raise RuntimeError("down")

        monkeypatch.setattr(why_research, "offered_public_search", offered)
        monkeypatch.setattr(why_research, "search_public_web", failing)

        research = await research_work(WhySubject("Fight Club", 1999), owner=uuid4(), language="fr")

        assert research.status == "unavailable" and research.failed is True
        assert research.provider == "brave" and research.searched == 2

    async def test_pages_are_read_and_an_unreadable_one_keeps_its_excerpt(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def offered(owner: Any) -> tuple[str, None]:
            return "searxng", None

        async def search(
            owner: Any, language: str, query: str, *rest: Any, **named: Any
        ) -> list[WebLink]:
            if "critique" in query:
                return [
                    _link("https://www.telerama.fr/a", excerpt="Extrait A."),
                    _link("https://www.premiere.fr/b", excerpt="Extrait B."),
                ]
            return []

        async def read(url: str, client: Any, robots: Any) -> str | None:
            return "La page lue." if url.endswith("/a") else None

        monkeypatch.setattr(why_research, "offered_public_search", offered)
        monkeypatch.setattr(why_research, "search_public_web", search)
        monkeypatch.setattr(why_research, "_read", read)

        research = await research_work(WhySubject("Fight Club", 1999), owner=uuid4(), language="fr")

        assert research.status == "used"
        assert [(page.text, page.read) for page in research.pages] == [
            ("La page lue.", "page"),
            ("Extrait B.", "excerpt"),
        ]
        assert research.pages_asked == 2 and research.pages_opened == 1

    async def test_a_wait_that_ends_keeps_what_answered_and_counts_the_searches_made(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[str] = []

        async def offered(owner: Any) -> tuple[str, None]:
            return "searxng", None

        async def search(
            owner: Any, language: str, query: str, *rest: Any, **named: Any
        ) -> list[WebLink]:
            asked.append(query)
            if len(asked) == 1:
                return [_link("https://www.telerama.fr/a", excerpt="Extrait A.")]
            await asyncio.sleep(10)
            return []

        monkeypatch.setattr(why_research, "offered_public_search", offered)
        monkeypatch.setattr(why_research, "search_public_web", search)
        monkeypatch.setattr(why_research, "MEDIA_AI_WHY_RESEARCH_SECONDS", 0.05)

        research = await research_work(
            WhySubject("Fight Club", 1999, ("David Fincher",)), owner=uuid4(), language="fr"
        )

        # Three searches were planned, two were made: the second outlived the wait.
        assert len(asked) == 2 and research.searched == 2
        assert research.status == "used"
        assert [(page.text, page.read) for page in research.pages] == [("Extrait A.", "excerpt")]


def _credit(
    work_id: int, *, kind: str = "movie", job: str = "Director", **more: Any
) -> dict[str, Any]:
    title = {"title": f"Film {work_id}"} if kind == "movie" else {"name": f"Series {work_id}"}
    return {"id": work_id, "media_type": kind, "job": job, **title, **more}


class TestACareer:
    def test_only_directed_or_created_works_once_each(self) -> None:
        works = works_of(
            {
                "crew": [
                    _credit(1, release_date="1999-10-15", vote_average=8.4, vote_count=30000),
                    _credit(1, job="Creator"),
                    _credit(2, job="Producer"),
                    _credit(3, kind="tv", job="Creator", first_air_date="2017-10-13"),
                    {"id": 4, "media_type": "person", "job": "Director"},
                ]
            }
        )

        assert [(work.kind, work.tmdb_id, work.role, work.release) for work in works] == [
            ("movie", 1, "director", date(1999, 10, 15)),
            ("tv", 3, "creator", date(2017, 10, 13)),
        ]

    def test_the_most_noted_other_works_the_latest_first_the_work_itself_left_out(self) -> None:
        crew = [
            _credit(index, release_date=f"{1990 + index}-01-01", vote_count=index * 10)
            for index in range(1, MEDIA_AI_WHY_CAREER_WORKS_MAX + 4)
        ]
        page = page_from({"name": "Jane Doe", "combined_credits": {"crew": crew}})
        assert page is not None
        person = CareerPerson(tmdb_id=9, name="Jane Doe", role="director")

        career = career_from(person, page, biography="", exclude=("movie", crew[-1]["id"]))

        # The work itself is no « other work »; the total stays exact past the list's cut.
        assert career.works_total == len(crew) - 1
        assert len(career.works) == MEDIA_AI_WHY_CAREER_WORKS_MAX
        years = [work.year or 0 for work in career.works]
        assert years == sorted(years, reverse=True)
        assert crew[-1]["id"] not in {work.tmdb_id for work in career.works}
        assert career.biography is None
