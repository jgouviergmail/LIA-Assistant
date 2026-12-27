"""A fact-check keeps what its evidence carries: claims the article states, verdicts it can rest."""

import asyncio
import json
from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from src.core.config import settings
from src.core.constants import (
    NEWS_AI_QUOTE_MAX_CHARS,
    NEWS_ARTICLE_SLOT,
    NEWS_FACT_CLAIMS_CHECKED_MAX,
    NEWS_FACT_CLAIMS_LISTED_MAX,
    NEWS_FACT_PASSAGES_PER_PAGE,
    NEWS_FACT_SEARCHES_MAX,
    NEWS_FACT_SIGNAL_WHY_MAX_CHARS,
    NEWS_FACT_SIGNALS_MAX,
    NEWS_FACT_SOURCES_PER_CLAIM_MAX,
    NEWS_FACT_SOURCES_PER_CLAIM_MIN,
)
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.connectors.instance_search import WebLink
from src.domains.news.ai import web_context
from src.domains.news.ai.planning import assist_slot, plan_assist
from src.domains.news.ai.requests import NewsAssistCommand
from src.domains.news.ai.schemas import (
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsEvidence,
    NewsEvidenceArticle,
)
from src.domains.news.ai.validation import NewsAnswerRefused
from src.domains.news.factcheck import research
from src.domains.news.factcheck.registry import (
    EVIDENTIAL,
    FACT_REFLEXES,
    FACT_SOURCES,
    FactDomain,
    SourceNature,
    sources_of,
)
from src.domains.news.factcheck.schemas import (
    FactConfidence,
    FactReading,
    FactVerdict,
    NewsClaimsAnswer,
    NewsFactCheckAnswer,
    NewsFactClaim,
    NewsFactClaimDraft,
    NewsFactDocument,
    NewsFactEvidenceDraft,
    NewsFactInputs,
    NewsFactResearch,
    NewsFactSignalDraft,
    NewsFactVerdictDraft,
)
from src.domains.news.factcheck.settlement import admit_claims, settle_fact_check
from src.domains.news.job_state import NewsCallPermit
from src.domains.news.translation.schemas import NewsContentRef, NewsFigureMark
from src.infrastructure.scheduler import news_model
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

# The article as a publisher sets it: a typographic apostrophe and non-breaking spaces.
ARTICLE = (
    NewsBlock("title", "heading", "L’inflation ralentit en novembre"),
    NewsBlock(
        "b1",
        "paragraph",
        "Les prix ont augmenté de 2,1 % sur un an en novembre 2026, selon l’Insee.",
    ),
    NewsBlock("b2", "paragraph", "Le ministre juge ce résultat encourageant."),
)
PASSAGE = "En novembre 2026, les prix à la consommation augmentent de 2,1 % sur un an."


def draft(**changes: Any) -> NewsFactClaimDraft:
    values: dict[str, Any] = {
        "statement": "En novembre 2026, les prix ont augmenté de 2,1 % sur un an en France.",
        "kind": "figure",
        "block": "b1",
        # Retyped in plain typography, as a model copies it.
        "quote": "Les prix ont augmenté de 2,1 % sur un an en novembre 2026",
        "domains": [FactDomain.STATISTICS],
        "sources": ["insee", "eurostat"],
        "queries": ["inflation novembre 2026 indice des prix"],
    }
    return NewsFactClaimDraft(**{**values, **changes})


def claim(number: int = 1, sources: Sequence[str] = ("insee", "eurostat")) -> NewsFactClaim:
    return NewsFactClaim(
        id=number,
        statement="En novembre 2026, les prix ont augmenté de 2,1 % sur un an en France.",
        kind="figure",
        block="b1",
        quote="Les prix ont augmenté de 2,1 % sur un an en novembre 2026",
        domains=(FactDomain.STATISTICS,),
        sources=tuple(sources),
        queries=("inflation novembre 2026 indice des prix", "IPC novembre 2026"),
    )


def document(
    number: int, source: str, *, read: FactReading = "page", text: str = PASSAGE, for_claim: int = 1
) -> NewsFactDocument:
    return NewsFactDocument(
        id=number,
        claim=for_claim,
        source=source,
        url=f"https://{FACT_SOURCES[source].site}/page-{number}",
        title="Indice des prix à la consommation",
        read=read,
        blocks=(
            NewsBlock("title", "heading", "Indice des prix"),
            NewsBlock("p1", "paragraph", text),
        ),
    )


def inputs(*documents: NewsFactDocument, claims: Sequence[NewsFactClaim] = ()) -> NewsFactInputs:
    return NewsFactInputs(
        claims_job=uuid4(),
        claims=tuple(claims) or (claim(),),
        research=NewsFactResearch(
            status="used" if documents else "empty", provider="searxng", documents=documents
        ),
    )


def verdict(
    stated: FactVerdict,
    *cited: int,
    confidence: FactConfidence = "high",
    quote: str = "les prix à la consommation augmentent de 2,1 % sur un an",
    date: str = "novembre 2026",
    for_claim: int = 1,
) -> NewsFactVerdictDraft:
    return NewsFactVerdictDraft(
        claim=for_claim,
        verdict=stated,
        evidence=[
            NewsFactEvidenceDraft(
                document=number,
                block="p1",
                quote=quote,
                fact="Hausse de 2,1 %",
                value="2,1 %",
                date=date,
            )
            for number in cited
        ],
        context="Indice national, hors tabac non précisé.",
        confidence=confidence,
        confidence_reason="Une source primaire, publiée le mois même.",
        unverified="",
    )


def settled(answer: Sequence[NewsFactVerdictDraft], given: NewsFactInputs) -> Any:
    return settle_fact_check(
        NewsFactCheckAnswer(language="fr", verdicts=list(answer)), given, language="fr"
    ).verdicts


# --- The referential ---------------------------------------------------------------------


def test_every_domain_offers_enough_sources_and_its_reflex() -> None:
    for domain in FactDomain:
        offered = sources_of(domain)
        assert len(offered) >= NEWS_FACT_SOURCES_PER_CLAIM_MIN, domain
        assert any(source.nature in EVIDENTIAL for source in offered), domain
        assert FACT_REFLEXES[domain].strip()
    assert len({source.site for source in FACT_SOURCES.values()}) == len(FACT_SOURCES)


def test_a_source_holds_its_own_pages_and_no_other() -> None:
    insee, eurostat = FACT_SOURCES["insee"], FACT_SOURCES["eurostat"]
    assert insee.holds("https://www.insee.fr/fr/statistiques/123")
    assert insee.holds("https://bdm.insee.fr/series/1")
    assert not insee.holds("https://insee.fr.example.org/x")
    assert not insee.holds("https://example.org/insee.fr")
    # A source declared by a path prefix holds that part of its host alone.
    assert eurostat.site == "ec.europa.eu/eurostat"
    assert eurostat.holds("https://ec.europa.eu/eurostat/web/products/1")
    assert not eurostat.holds("https://ec.europa.eu/commission/presscorner/1")
    # A path that only begins with the same letters is another part of the host.
    assert not eurostat.holds("https://ec.europa.eu/eurostatistics/1")
    assert not eurostat.holds("not an address")


def test_the_owner_s_comparison_tools_never_establish_a_fact() -> None:
    for key in ("ground_news", "allsides", "icij", "google_scholar"):
        assert FACT_SOURCES[key].nature not in EVIDENTIAL
    assert FACT_SOURCES["legifrance"].nature == SourceNature.PRIMARY
    assert FACT_SOURCES["ap"].nature == FACT_SOURCES["reuters"].nature == SourceNature.AGENCY


# --- The claims --------------------------------------------------------------------------


def test_a_claim_is_kept_with_the_article_s_own_spelling() -> None:
    result = admit_claims(NewsClaimsAnswer(language="fr", claims=[draft()]), ARTICLE, language="fr")
    assert result.listed == 1 and result.withdrawn == 0 and result.unchecked == 0
    kept = result.claims[0]
    assert kept.id == 1 and kept.quote in ARTICLE[1].text and " " in kept.quote
    assert kept.sources == ("insee", "eurostat")


def test_a_claim_the_article_does_not_state_is_withdrawn_and_counted() -> None:
    answer = NewsClaimsAnswer(
        language="fr",
        claims=[
            draft(quote="Les prix ont augmenté de 3,4 % sur un an"),
            draft(block="missing"),
            draft(),
        ],
    )
    result = admit_claims(answer, ARTICLE, language="fr")
    assert result.listed == 3 and result.withdrawn == 2
    assert [kept.id for kept in result.claims] == [1]


def test_sources_are_the_declared_ones_of_the_claim_s_domains_completed_to_the_floor() -> None:
    # An invented key, a source of another domain and a duplicate are dropped; the domain
    # then supplies its first sources able to establish a fact.
    asked = draft(sources=["wikipedia", "legifrance", "insee", "insee"])
    kept = admit_claims(NewsClaimsAnswer(language="fr", claims=[asked]), ARTICLE, language="fr")
    chosen = kept.claims[0].sources
    assert chosen[0] == "insee" and "legifrance" not in chosen and "wikipedia" not in chosen
    assert NEWS_FACT_SOURCES_PER_CLAIM_MIN <= len(chosen) <= NEWS_FACT_SOURCES_PER_CLAIM_MAX
    assert all(FACT_SOURCES[key].domain == FactDomain.STATISTICS for key in chosen)


def test_what_a_check_leaves_out_is_counted_exactly() -> None:
    answer = NewsClaimsAnswer(language="fr", claims=[draft()] * NEWS_FACT_CLAIMS_LISTED_MAX)
    result = admit_claims(answer, ARTICLE, language="fr")
    assert len(result.claims) == NEWS_FACT_CLAIMS_CHECKED_MAX
    assert result.unchecked == NEWS_FACT_CLAIMS_LISTED_MAX - NEWS_FACT_CLAIMS_CHECKED_MAX
    assert result.capped and [kept.id for kept in result.claims] == [1, 2, 3, 4, 5]


def test_an_article_with_no_checkable_fact_is_an_empty_result_and_another_language_a_refusal() -> (
    None
):
    empty = admit_claims(NewsClaimsAnswer(language="fr", claims=[]), ARTICLE, language="fr")
    assert empty.claims == () and empty.listed == 0 and not empty.capped
    with pytest.raises(NewsAnswerRefused) as refusal:
        admit_claims(NewsClaimsAnswer(language="en", claims=[draft()]), ARTICLE, language="fr")
    assert refusal.value.code == "news_fact_target_language"


# --- The verdicts ------------------------------------------------------------------------


def test_one_primary_source_read_on_its_page_settles_a_fact() -> None:
    (kept,) = settled([verdict("confirmed", 2)], inputs(document(2, "insee")))
    assert kept.verdict == "confirmed" and kept.lowered is None and kept.confidence == "high"
    (evidence,) = kept.evidence
    # The passage is given back as its page spells it, and its date is carried by the page.
    assert evidence.quote in PASSAGE and evidence.date == "novembre 2026"
    assert evidence.value == "2,1 %"


@pytest.mark.parametrize(
    "stated,lowered", [("confirmed", "mostly_confirmed"), ("false", "mostly_false")]
)
def test_a_single_secondary_source_never_settles_a_fact(
    stated: FactVerdict, lowered: FactVerdict
) -> None:
    (kept,) = settled([verdict(stated, 2)], inputs(document(2, "owid")))
    assert kept.verdict == lowered and kept.stated == stated
    assert kept.lowered == "single_source" and kept.confidence == "medium"


def test_two_independent_sources_settle_a_fact_and_two_pages_of_one_source_do_not() -> None:
    two = inputs(document(2, "ap"), document(3, "reuters"))
    (kept,) = settled([verdict("confirmed", 2, 3)], two)
    assert kept.verdict == "confirmed" and len(kept.evidence) == 2
    same = inputs(document(2, "ap"), document(3, "ap"))
    (again,) = settled([verdict("confirmed", 2, 3)], same)
    assert again.verdict == "mostly_confirmed" and again.lowered == "single_source"


def test_a_passage_its_page_does_not_hold_is_set_aside_and_nothing_left_is_unverifiable() -> None:
    wrong = verdict("confirmed", 2, quote="les prix augmentent de 9,9 % sur un an")
    (kept,) = settled([wrong], inputs(document(2, "insee")))
    assert kept.verdict == "unverifiable" and kept.lowered == "no_evidence"
    assert kept.evidence == () and kept.withdrawn == 1 and kept.confidence == "low"
    assert kept.stated == "confirmed" and kept.confidence_stated == "high"


def test_a_comparison_tool_is_never_evidence_whatever_the_model_cites() -> None:
    given = inputs(document(2, "ground_news"), document(3, "owid"))
    (kept,) = settled([verdict("confirmed", 2, 3)], given)
    assert [evidence.document for evidence in kept.evidence] == [3]
    assert kept.withdrawn == 1 and kept.verdict == "mostly_confirmed"


def test_a_date_the_page_does_not_carry_is_shown_as_undated() -> None:
    (kept,) = settled([verdict("confirmed", 2, date="mars 2019")], inputs(document(2, "insee")))
    assert kept.evidence[0].date is None and kept.verdict == "confirmed"
    (plain,) = settled(
        [verdict("confirmed", 2, date="le mois dernier")], inputs(document(2, "insee"))
    )
    assert plain.evidence[0].date is None


def test_what_the_search_alone_showed_never_carries_a_high_confidence() -> None:
    (kept,) = settled([verdict("confirmed", 2)], inputs(document(2, "insee", read="excerpt")))
    assert kept.verdict == "confirmed" and kept.confidence == "medium"
    assert kept.confidence_stated == "high"


def test_a_claim_the_model_skipped_is_unverifiable_and_an_unknown_document_is_set_aside() -> None:
    claims = (claim(1), claim(2))
    given = inputs(document(2, "insee"), claims=claims)
    answer = [verdict("confirmed", 9, for_claim=1)]
    first, second = settled(answer, given)
    assert first.verdict == "unverifiable" and first.lowered == "no_evidence"
    assert second.verdict == "unverifiable" and second.lowered == "no_answer"
    assert second.stated is None and second.confidence == "low"


def test_a_verdict_in_another_language_is_refused_whole() -> None:
    with pytest.raises(NewsAnswerRefused):
        settle_fact_check(NewsFactCheckAnswer(language="en", verdicts=[]), inputs(), language="fr")


# --- The research ------------------------------------------------------------------------


def test_the_passages_kept_are_the_ones_that_hold_the_claim_s_figures() -> None:
    page = (
        NewsBlock("a", "paragraph", "Mentions légales et contact de l’institut."),
        NewsBlock("b", "paragraph", PASSAGE),
        NewsBlock("c", "paragraph", "Les prix de l’énergie reculent sur un an."),
        NewsBlock("d", "paragraph", "Série longue de l’indice depuis 1990."),
        NewsBlock("e", "paragraph", "Novembre 2026 : inflation sous-jacente de 1,8 %."),
    )
    kept = research.passages_for(claim(), page)
    assert len(kept) <= NEWS_FACT_PASSAGES_PER_PAGE and kept[0].id == "b"
    assert "a" not in {block.id for block in kept}
    assert research.passages_for(claim(), (page[0],)) == ()


def test_the_pages_kept_hold_the_claim_and_the_closest_comes_first_never_merely_the_first() -> None:
    lookup = research._Lookup(claim(), FACT_SOURCES["insee"], "inflation novembre 2026")
    beside = WebLink("Organigramme", "https://www.insee.fr/fr/information/1", "Direction.", "")
    links = [
        beside,
        WebLink("Inflation en novembre", "https://www.insee.fr/fr/statistiques/3", "Note.", ""),
        WebLink(
            "Indice des prix",
            "https://www.insee.fr/fr/statistiques/2",
            "Les prix augmentent de 2,1 % en novembre 2026.",
            "",
        ),
        WebLink("Indice des prix", "https://example.org/copie", "Les prix : 2,1 %.", ""),
    ]
    kept = research._matches(lookup, links)
    # The engine's first link says nothing of the claim, and a copy elsewhere is no source.
    assert [page.url.rsplit("/", 1)[1] for page in kept] == ["2", "3"]
    assert kept[0].leading and not kept[1].leading and kept[0].score > kept[1].score
    assert research._matches(lookup, [beside]) == []


def test_every_claim_is_searched_before_any_gets_a_second_source_and_the_rest_is_named() -> None:
    claims = [claim(number, ("insee", "eurostat", "owid", "world_bank")) for number in range(1, 6)]
    lookups, left_out = research._lookups(claims)
    assert len(lookups) == NEWS_FACT_SEARCHES_MAX
    assert [lookup.claim.id for lookup in lookups[:5]] == [1, 2, 3, 4, 5]
    assert {lookup.source.key for lookup in lookups[:5]} == {"insee"}
    assert len(left_out) == 5 * 4 - NEWS_FACT_SEARCHES_MAX
    assert {gap.reason for gap in left_out} == {"not_searched"}


async def _researched(
    monkeypatch: pytest.MonkeyPatch,
    links: dict[str, list[WebLink] | Exception],
    read: dict[str, tuple[NewsBlock, ...]],
) -> research.NewsFactReading:
    """Research one claim with a scripted search and scripted pages; nothing leaves the test."""
    asked: list[str] = []

    async def offered(owner: UUID) -> tuple[str, None]:
        return "searxng", None

    async def search(
        owner: UUID, language: str, query: str, provider: str, key: str | None
    ) -> list[WebLink]:
        asked.append(query)
        site = query.rsplit("site:", 1)[1]
        answer = links.get(site, [])
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def pages(found: Sequence[Any], reads: research.PageReads) -> None:
        leading = [index for index, page in enumerate(found) if page.leading]
        reads.asked += len(leading)
        reads.opened += sum(found[index].url in read for index in leading)
        reads.passages.update(
            {index: read[found[index].url] for index in leading if found[index].url in read}
        )

    monkeypatch.setattr(web_context, "offered_search", offered)
    monkeypatch.setattr(web_context, "search_links", search)
    monkeypatch.setattr(research, "_read_pages", pages)
    reading = await research.research_claims(
        [claim(1, ("insee", "eurostat", "owid"))], owner=uuid4(), language="fr", first_number=2
    )
    # Each search is restricted to the site of the source it asks.
    assert all("site:" in query for query in asked)
    return reading


async def test_a_page_read_gives_its_passages_and_an_unread_one_what_the_search_showed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    insee = "https://www.insee.fr/fr/statistiques/1"
    owid = "https://ourworldindata.org/inflation"
    reading = await _researched(
        monkeypatch,
        links={
            "insee.fr": [
                WebLink("Hors sujet", "https://example.org/insee", "x", ""),
                WebLink("<b>Indice des prix</b>", insee, "Hausse de 2,1 % sur un an.", ""),
            ],
            "ec.europa.eu/eurostat": RuntimeError("search down"),
            "ourworldindata.org": [WebLink("Inflation", owid, "World inflation series.", "")],
        },
        read={insee: (NewsBlock("b", "paragraph", PASSAGE),)},
    )
    found = reading.research
    assert found.status == "used" and found.provider == "searxng" and found.searches == 3
    first, second = found.documents
    # A link outside the searched source is never taken for one of its pages.
    assert (first.id, first.source, first.read, first.url) == (2, "insee", "page", insee)
    assert first.title == "Indice des prix" and first.blocks[1].text == PASSAGE
    assert (second.id, second.source, second.read) == (3, "owid", "excerpt")
    assert [(gap.source, gap.reason) for gap in found.gaps] == [("eurostat", "search_failed")]
    assert not reading.failed
    # Both closest pages were asked, one could be read: what the register is told.
    assert (reading.pages_asked, reading.pages_opened) == (2, 1)


async def test_no_search_offered_is_said_disabled_and_a_search_that_never_answers_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def none(owner: UUID) -> tuple[None, None]:
        return None, None

    monkeypatch.setattr(web_context, "offered_search", none)
    reading = await research.research_claims(
        [claim()], owner=uuid4(), language="fr", first_number=2
    )
    assert reading.research.status == "disabled" and reading.research.searches == 0

    down = await _researched(
        monkeypatch,
        links={
            site: RuntimeError("down")
            for site in ("insee.fr", "ec.europa.eu/eurostat", "ourworldindata.org")
        },
        read={},
    )
    assert down.research.status == "unavailable" and down.failed
    assert {gap.reason for gap in down.research.gaps} == {"search_failed"}

    nothing = await _researched(monkeypatch, links={}, read={})
    assert nothing.research.status == "empty" and not nothing.failed
    assert {gap.reason for gap in nothing.research.gaps} == {"no_result"}


async def test_a_research_its_deadline_ends_keeps_what_it_found_and_names_what_it_did_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The searches made are counted (and filed), the pages found kept, the rest named."""
    insee = "https://www.insee.fr/fr/statistiques/1"

    async def offered(owner: UUID) -> tuple[str, None]:
        return "searxng", None

    async def search(
        owner: UUID, language: str, query: str, provider: str, key: str | None
    ) -> list[WebLink]:
        if "insee.fr" in query:
            return [WebLink("Indice des prix", insee, "Hausse de 2,1 % sur un an.", "")]
        await asyncio.sleep(30)
        return []

    monkeypatch.setattr(web_context, "offered_search", offered)
    monkeypatch.setattr(web_context, "search_links", search)
    monkeypatch.setattr(research, "NEWS_FACT_RESEARCH_SECONDS", 0.05)
    reading = await research.research_claims(
        [claim(1, ("insee", "eurostat", "owid"))], owner=uuid4(), language="fr", first_number=2
    )

    found = reading.research
    assert found.status == "used" and found.searches == 2 and not reading.failed
    assert [(document.source, document.read) for document in found.documents] == [
        ("insee", "excerpt")
    ]
    assert [(gap.source, gap.reason) for gap in found.gaps] == [
        ("eurostat", "timed_out"),
        ("owid", "timed_out"),
    ]


async def test_pages_read_before_the_deadline_are_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    insee = "https://www.insee.fr/fr/statistiques/1"
    owid = "https://ourworldindata.org/inflation"

    async def offered(owner: UUID) -> tuple[str, None]:
        return "searxng", None

    async def search(
        owner: UUID, language: str, query: str, provider: str, key: str | None
    ) -> list[WebLink]:
        if "insee.fr" in query:
            return [WebLink("Indice des prix", insee, "Hausse de 2,1 % sur un an.", "")]
        if "ourworldindata.org" in query:
            return [WebLink("Inflation", owid, "World inflation series.", "")]
        return []

    async def pages(found: Sequence[Any], reads: research.PageReads) -> None:
        reads.asked, reads.opened = 2, 1
        reads.passages[0] = (NewsBlock("b", "paragraph", PASSAGE),)
        await asyncio.sleep(30)

    monkeypatch.setattr(web_context, "offered_search", offered)
    monkeypatch.setattr(web_context, "search_links", search)
    monkeypatch.setattr(research, "_read_pages", pages)
    monkeypatch.setattr(research, "NEWS_FACT_RESEARCH_SECONDS", 0.05)
    reading = await research.research_claims(
        [claim(1, ("insee", "eurostat", "owid"))], owner=uuid4(), language="fr", first_number=2
    )

    assert [(document.source, document.read) for document in reading.research.documents] == [
        ("insee", "page"),
        ("owid", "excerpt"),
    ]
    # What was read before the deadline is told to the register as well.
    assert (reading.pages_asked, reading.pages_opened) == (2, 1)


async def test_the_closest_pages_are_asked_and_those_read_as_an_article_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A page whose reading began is asked; one read as an article is opened, passage or not."""
    lookup = research._Lookup(claim(), FACT_SOURCES["insee"], "indice")
    found = [
        research._Found(lookup, "https://www.insee.fr/a", "A", "a", 3, True),
        research._Found(lookup, "https://www.insee.fr/b", "B", "b", 2, True),
        research._Found(lookup, "https://www.insee.fr/c", "C", "c", 1, True),
        research._Found(lookup, "https://www.insee.fr/d", "D", "d", 0, False),
    ]
    answers: dict[str, tuple[NewsBlock, ...] | None] = {
        "https://www.insee.fr/a": (NewsBlock("b", "paragraph", PASSAGE),),
        "https://www.insee.fr/b": (),
        "https://www.insee.fr/c": None,
    }

    async def read(page: Any, client: Any, robots: Any) -> tuple[NewsBlock, ...] | None:
        return answers[page.url]

    monkeypatch.setattr(research, "_read", read)
    reads = research.PageReads()

    await research._read_pages(found, reads)

    assert (reads.asked, reads.opened, set(reads.passages)) == (3, 2, {0})


async def test_the_pages_a_research_read_are_filed_beside_its_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A page read through the public fetcher is the web-fetch capability, filed as one."""
    from src.domains.shared.consultation_surfaces import capability_domains

    filed: list[dict[str, Any]] = []
    monkeypatch.setattr(research, "record_surface_consultations", lambda **row: filed.append(row))
    insee = "https://www.insee.fr/fr/statistiques/1"
    reading = await _researched(
        monkeypatch,
        links={"insee.fr": [WebLink("Indice des prix", insee, "Hausse de 2,1 % sur un an.", "")]},
        read={insee: (NewsBlock("b", "paragraph", PASSAGE),)},
    )

    await research.file_fact_research(reading, owner=uuid4(), run_id="news:run")

    [row] = filed
    assert (row["surface"], row["run_id"]) == ("news_manual", "news:run")
    assert (row["opened"], row["failed"]) == (["searxng", "page"], [])
    assert capability_domains()["news_manual:page"] == "web_fetch"


async def test_pages_none_of_which_could_be_read_are_filed_as_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """« I could not read them » is not « they said nothing » (ADR-292)."""
    filed: list[dict[str, Any]] = []
    monkeypatch.setattr(research, "record_surface_consultations", lambda **row: filed.append(row))
    reading = research.NewsFactReading(
        NewsFactResearch(status="empty", provider="brave", searches=2),
        duration_ms=40,
        pages_asked=2,
    )

    await research.file_fact_research(reading, owner=uuid4(), run_id="news:run")

    [row] = filed
    assert (row["opened"], row["failed"]) == (["brave", "page"], ["page"])


# --- The two acts ------------------------------------------------------------------------


def _snapshot(
    action: NewsAssistKind,
    fact: NewsFactInputs | None = None,
    *,
    marks: tuple[NewsFigureMark, ...] = (),
) -> NewsAssistSnapshot:
    return NewsAssistSnapshot(
        action=action,
        evidence=NewsEvidence(
            language="fr",
            documents=(
                NewsEvidenceArticle(
                    id=1,
                    ref=NewsContentRef(saved_id=uuid4()),
                    title="L’inflation ralentit",
                    source_label="Le Quotidien",
                    published_at=None,
                    scope="full",
                    blocks=ARTICLE,
                    marks=marks,
                ),
            ),
            total=1,
        ),
        preferences_version=0,
        fact=fact,
    )


def test_the_first_act_reads_the_article_and_is_told_the_whole_referential() -> None:
    config = get_llm_config_for_agent(settings, assist_slot(NewsAssistKind.CLAIMS))
    unit = plan_assist(
        _snapshot(NewsAssistKind.CLAIMS), config=config, context_tokens=1_000_000
    ).units[0]
    assert assist_slot(NewsAssistKind.CLAIMS) == NEWS_ARTICLE_SLOT
    assert all(f"- {key}: " in unit.system for key in FACT_SOURCES)
    assert "{" + "sources" + "}" not in unit.system and "2,1" in unit.user
    assert "external_content" in unit.user and "2,1" not in unit.system
    assert unit.assist is not None and unit.assist.action == NewsAssistKind.CLAIMS


def test_the_second_act_reads_the_claims_and_their_passages_never_an_address_nor_the_article() -> (
    None
):
    given = inputs(document(2, "insee"), document(3, "ground_news"))
    config = get_llm_config_for_agent(settings, NEWS_ARTICLE_SLOT)
    unit = plan_assist(
        _snapshot(NewsAssistKind.FACT_CHECK, given), config=config, context_tokens=1_000_000
    ).units[0]
    assert all(f"- {domain.value}: " in unit.system for domain in FactDomain)
    words = unit.user
    assert "https://" not in words and "ministre" not in words
    payload = json.loads(words[words.index("{") : words.rindex("}") + 1])
    assert [shown["nature"] for shown in payload["documents"]] == ["primary", "comparison"]
    assert payload["claims"][0]["id"] == 1 and payload["documents"][0]["read"] == "page"


def test_a_figure_the_translation_could_not_vouch_for_is_checked_from_the_publisher_s_words() -> (
    None
):
    """Checked from the translation, a wrong figure would be blamed on the publisher."""
    config = get_llm_config_for_agent(settings, NEWS_ARTICLE_SLOT)
    original = "十一月の物価は前年比で二・一パーセント上昇した。"
    given = inputs(document(2, "insee"))

    def payload(action: NewsAssistKind, *marks: NewsFigureMark) -> dict[str, Any]:
        fact = given if action == NewsAssistKind.FACT_CHECK else None
        unit = plan_assist(
            _snapshot(action, fact, marks=marks), config=config, context_tokens=1_000_000
        ).units[0]
        assert "publisher's own words" in unit.system
        return json.loads(unit.user[unit.user.index("{") : unit.user.rindex("}") + 1])

    doubt = NewsFigureMark(block_id="b1", original=original)
    listed = payload(NewsAssistKind.CLAIMS, doubt)
    checked = payload(NewsAssistKind.FACT_CHECK, doubt)
    elsewhere = payload(NewsAssistKind.FACT_CHECK, NewsFigureMark(block_id="b2", original="大臣"))

    assert listed["article"]["marks"] == [{"block": "b1", "original": original}]
    assert checked["claims"][0]["publisher_words"] == original
    assert "publisher_words" not in elsewhere["claims"][0]
    # Without a doubt, both acts read exactly what they always did.
    assert "marks" not in payload(NewsAssistKind.CLAIMS)["article"]
    assert "publisher_words" not in payload(NewsAssistKind.FACT_CHECK)["claims"][0]


async def test_each_act_asks_its_own_schema_and_stores_what_the_code_admitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[type] = []
    given = inputs(document(2, "owid"))

    async def structured(llm: Any, messages: Any, schema: type, **_: Any) -> Any:
        asked.append(schema)
        if schema is NewsClaimsAnswer:
            return NewsClaimsAnswer(language="fr", claims=[draft()])
        return NewsFactCheckAnswer(language="fr", verdicts=[verdict("confirmed", 2)])

    monkeypatch.setattr(news_model, "get_structured_output", structured)
    config = get_llm_config_for_agent(settings, NEWS_ARTICLE_SLOT)
    permit = NewsCallPermit(uuid4(), uuid4(), uuid4(), 0, Decimal(1))

    async def answer(snapshot: NewsAssistSnapshot) -> dict[str, Any]:
        unit = plan_assist(snapshot, config=config, context_tokens=1_000_000).units[0]
        stored = await news_model._answer(None, unit, config, {}, permit, NEWS_ARTICLE_SLOT)  # type: ignore[arg-type]
        return json.loads(stored)

    claims = await answer(_snapshot(NewsAssistKind.CLAIMS))
    assert claims["claims"][0]["quote"] in ARTICLE[1].text and claims["checked_max"] >= 1
    # The verdict stored is the code's, not the model's: one secondary source settles nothing.
    check = await answer(_snapshot(NewsAssistKind.FACT_CHECK, given))
    assert check["verdicts"][0]["verdict"] == "mostly_confirmed"
    assert check["verdicts"][0]["stated"] == "confirmed"
    assert asked == [NewsClaimsAnswer, NewsFactCheckAnswer]


def test_claims_belong_to_a_fact_check_alone_and_a_fact_check_names_its_first_act() -> None:
    with pytest.raises(ValidationError):
        _snapshot(NewsAssistKind.SUMMARIZE, inputs(document(2, "insee")))
    ref = NewsContentRef(saved_id=uuid4())
    asked = NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.CLAIMS, refs=(ref,))
    assert asked.claims_job_id is None
    with pytest.raises(ValidationError):
        NewsAssistCommand(command_id=uuid4(), action=NewsAssistKind.FACT_CHECK, refs=(ref,))
    with pytest.raises(ValidationError):
        NewsAssistCommand(
            command_id=uuid4(), action=NewsAssistKind.SUMMARIZE, refs=(ref,), claims_job_id=uuid4()
        )
    check = NewsAssistCommand(
        command_id=uuid4(), action=NewsAssistKind.FACT_CHECK, refs=(ref,), claims_job_id=uuid4()
    )
    assert check.scope == "body"


# --- What else the article says, and what is corrected (owner's method, 2026-12-05) ------


def test_a_flagged_statement_is_kept_with_the_article_s_words_and_a_listed_kind() -> None:
    answer = NewsClaimsAnswer(
        language="fr",
        claims=[draft()],
        signals=[
            # Kept: its words are in the block it names, typography aside.
            NewsFactSignalDraft(
                kind="opinion",
                block="b2",
                quote="Le ministre juge ce résultat encourageant",
                why="Une appréciation du ministre, rapportée comme telle.",
            ),
            # Kept, its reason cut on a word to its bound.
            NewsFactSignalDraft(
                kind="loaded_wording",
                block="title",
                quote="L'inflation ralentit",
                why="mot " * NEWS_FACT_SIGNAL_WHY_MAX_CHARS,
            ),
            # Set aside: a kind off the list.
            NewsFactSignalDraft(kind="rumour", block="b2", quote="Le ministre", why="Une rumeur."),
            # Set aside: words the article does not hold.
            NewsFactSignalDraft(
                kind="unsupported", block="b1", quote="selon des experts", why="Sans source."
            ),
        ],
    )

    result = admit_claims(answer, ARTICLE, language="fr")

    assert [signal.kind for signal in result.signals] == ["opinion", "loaded_wording"]
    # The article's own spelling: its typographic apostrophe.
    assert result.signals[1].quote == "L’inflation ralentit"
    assert len(result.signals[1].why) <= NEWS_FACT_SIGNAL_WHY_MAX_CHARS
    assert result.signals_withdrawn == 2
    # The claims are untouched by what is flagged beside them.
    assert len(result.claims) == 1


def test_a_flagged_quote_is_held_to_the_bound_its_prompt_publishes() -> None:
    words = " ".join(["mot"] * NEWS_AI_QUOTE_MAX_CHARS)
    long_block = NewsBlock("long", "paragraph", words)
    answer = NewsClaimsAnswer(
        language="fr",
        claims=[draft()],
        signals=[
            NewsFactSignalDraft(kind="imprecision", block="long", quote=words, why="Trop vague.")
        ],
    )

    [signal] = admit_claims(answer, (*ARTICLE, long_block), language="fr").signals

    # Cut on a word, its ellipsis saying so: the article's words, never more than published.
    assert len(signal.quote) <= NEWS_AI_QUOTE_MAX_CHARS
    assert signal.quote.endswith("…") and words.startswith(signal.quote.removesuffix("…"))


def test_a_kind_spelled_otherwise_is_read_as_listed_and_the_cut_is_counted() -> None:
    spelled = NewsFactSignalDraft(
        kind=" Loaded-Wording ", block="title", quote="L'inflation ralentit", why="Un mot choisi."
    )
    many = [
        NewsFactSignalDraft(
            kind="OPINION",
            block="b2",
            quote="Le ministre juge ce résultat encourageant",
            why=f"Appréciation {index}.",
        )
        for index in range(NEWS_FACT_SIGNALS_MAX + 1)
    ]
    answer = NewsClaimsAnswer(language="fr", claims=[draft()], signals=[spelled, *many])

    result = admit_claims(answer, ARTICLE, language="fr")

    # Capitals, spaces and hyphens are a spelling, mechanically repaired (ADR-184).
    assert [signal.kind for signal in result.signals[:2]] == ["loaded_wording", "opinion"]
    assert len(result.signals) == NEWS_FACT_SIGNALS_MAX
    # The most telling first: what lies beyond the bound is counted, never silently dropped.
    assert result.signals_cut == 2
    assert result.signals_withdrawn == 0


def test_a_correction_is_kept_when_kept_passages_settle_something_to_correct() -> None:
    wrong = verdict("false", 2, 3).model_copy(
        update={"correction": "Selon l’Insee, la hausse est de 2,1 % sur un an, non de 3 %."}
    )
    confirmed = verdict("confirmed", 2).model_copy(update={"correction": "Rien à corriger."})
    (corrected,), (kept,) = (
        settled([wrong], inputs(document(2, "insee"), document(3, "eurostat"))),
        settled([confirmed], inputs(document(2, "insee"))),
    )

    assert corrected.verdict == "false"
    assert corrected.correction == "Selon l’Insee, la hausse est de 2,1 % sur un an, non de 3 %."
    # A confirmed fact has nothing to correct.
    assert kept.correction is None


def test_a_correction_with_no_passage_left_is_dropped() -> None:
    invented = verdict("false", 2, quote="une phrase que la page ne contient pas").model_copy(
        update={"correction": "La vraie valeur serait 4 %."}
    )

    (kept,) = settled([invented], inputs(document(2, "insee")))

    assert kept.verdict == "unverifiable" and kept.correction is None
