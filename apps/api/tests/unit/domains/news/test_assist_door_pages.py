"""A search's pages never make an explanation that fits without them fail."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import NEWS_ARTICLE_SLOT
from src.core.exceptions import BaseAPIException
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.ai import door
from src.domains.news.ai.planning import plan_assist
from src.domains.news.ai.schemas import (
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsEvidence,
    NewsEvidenceArticle,
    NewsWebContext,
    NewsWebSource,
)
from src.domains.news.translation.schemas import NewsContentRef
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

PAGE_WORDS = "Une étude voisine couvre vingt années d'observations du littoral."


def explanation(*, pages: bool) -> NewsAssistSnapshot:
    article = NewsEvidenceArticle(
        id=1,
        ref=NewsContentRef(saved_id=uuid4()),
        title="Observations",
        source_label="Observatoire",
        published_at=None,
        scope="full",
        blocks=(NewsBlock("body", "paragraph", "Le littoral est observé depuis douze ans."),),
    )
    page = NewsWebSource(
        id=2,
        url="https://autre.example/analyse",
        site="autre.example",
        title="Analyse du littoral",
        blocks=(NewsBlock("web_excerpt", "paragraph", PAGE_WORDS),),
    )
    return NewsAssistSnapshot(
        action=NewsAssistKind.EXPLAIN,
        evidence=NewsEvidence(language="fr", documents=(article,), total=1),
        preferences_version=0,
        web=NewsWebContext(
            status="used" if pages else "empty",
            provider="searxng",
            query="Observations",
            searched_at=datetime(2026, 12, 1, 10, tzinfo=UTC),
            sources=(page,) if pages else (),
        ),
    )


def window_fitting(snapshot: NewsAssistSnapshot, monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve the slot's window to exactly what this snapshot's plan needs."""
    config = get_llm_config_for_agent(settings, NEWS_ARTICLE_SLOT)
    plan = plan_assist(snapshot, config=config, context_tokens=10**9)
    bound = plan.units[0].input_tokens + config.max_tokens
    monkeypatch.setattr(
        door, "resolve_context_window_for_slot", lambda *_, **__: SimpleNamespace(tokens=bound)
    )


async def test_pages_that_do_not_fit_are_set_aside_and_said_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searched = explanation(pages=True)
    assert searched.web is not None
    lighter = door._without_pages(searched)
    assert lighter is not None
    # The window holds the article and the stated cut, not the pages.
    window_fitting(lighter, monkeypatch)
    plan = await door._plan_explained(searched)
    kept = plan.units[0].assist
    assert kept is not None and kept.web is not None
    assert kept.web.status == "omitted" and kept.web.sources == ()
    # What was searched, and where, stays said: only the pages left.
    assert kept.web.provider == "searxng" and kept.web.query == "Observations"
    assert kept.web.searched_at == searched.web.searched_at
    assert PAGE_WORDS not in plan.units[0].user
    assert kept.evidence == searched.evidence


async def test_pages_that_fit_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    searched = explanation(pages=True)
    window_fitting(searched, monkeypatch)
    plan = await door._plan_explained(searched)
    assert plan.units[0].assist == searched
    assert PAGE_WORDS in plan.units[0].user


async def test_an_act_too_large_without_any_page_is_still_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alone = explanation(pages=False)
    assert door._without_pages(alone) is None
    monkeypatch.setattr(
        door, "resolve_context_window_for_slot", lambda *_, **__: SimpleNamespace(tokens=1)
    )
    with pytest.raises(BaseAPIException) as refused:
        await door._plan_explained(alone)
    assert refused.value.status_code == 422
