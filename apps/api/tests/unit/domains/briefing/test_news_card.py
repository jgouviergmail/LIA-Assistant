"""News is a passive local card; hiding it or synthesizing other cards cannot open it."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.briefing import section_outcomes, service
from src.domains.briefing.constants import SECTION_NAMES, SECTIONS_NOT_SUMMARISED
from src.domains.briefing.prompt_cards import _iter_cards
from src.domains.briefing.schemas import CardsBundle, CardSection, CardStatus
from src.domains.briefing.text_cache import project_cards
from src.domains.users.models import User

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 1, tzinfo=UTC)


async def test_hidden_news_never_reads_a_source_or_even_its_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = User(
        id=uuid4(), language="fr", timezone="UTC", briefing_preferences={"hidden": ["news"]}
    )
    reader = service.BriefingService(owner)
    fetch = AsyncMock(side_effect=AssertionError("hidden News read"))
    cache = AsyncMock(side_effect=AssertionError("hidden News cache read"))
    monkeypatch.setattr(service, "fetch_news", fetch)
    monkeypatch.setattr(reader, "_read_cache", cache)
    plan = next(plan for plan in reader.plans() if plan.name == "news")
    assert plan.force and not plan.cache_eligible and plan.ttl > 0
    section = await reader.read_plan(plan)
    assert section.status is CardStatus.HIDDEN
    fetch.assert_not_called()
    cache.assert_not_called()


def test_old_bundle_and_prompt_threshold_cannot_turn_news_into_implicit_ai() -> None:
    assert "news" in SECTION_NAMES and "news" in SECTIONS_NOT_SUMMARISED
    old = {
        name: CardSection(status=CardStatus.EMPTY, generated_at=NOW)
        for name in SECTION_NAMES
        if name != "news"
    }
    bundle = CardsBundle(**old)
    assert bundle.news.status is CardStatus.NOT_CONFIGURED
    bundle = bundle.model_copy(update={"news": CardSection(status=CardStatus.OK, generated_at=NOW)})
    assert all(section.status is CardStatus.EMPTY for section in _iter_cards(bundle))


def test_news_changes_never_invalidate_unrelated_paid_dashboard_words() -> None:
    bundle = CardsBundle(
        **{name: CardSection(status=CardStatus.EMPTY, generated_at=NOW) for name in SECTION_NAMES}
    )
    changed = bundle.model_copy(
        update={
            "news": CardSection(
                status=CardStatus.ERROR, generated_at=NOW, error_code="database_down"
            )
        }
    )
    assert project_cards(bundle) == project_cards(changed)
    assert "news" not in project_cards(bundle)[1]


async def test_failed_news_read_never_serves_last_good_without_current_ownership(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stale = AsyncMock(side_effect=AssertionError("ownership unknown: must not read old words"))
    marker = AsyncMock()
    monkeypatch.setattr(section_outcomes, "_attach_stale", stale)
    monkeypatch.setattr(section_outcomes, "_write_marker", marker)
    section = CardSection(status=CardStatus.ERROR, generated_at=NOW, error_code="internal_error")
    result, origin = await section_outcomes.persist_live_outcome(
        "news",
        section,
        ttl=60,
        generation="0",
        keys=section_outcomes.section_keys(
            user_id=uuid4(), language="fr", section="news", cache_section="news"
        ),
    )
    assert result.data is None and origin == section_outcomes.ORIGIN_LIVE
    stale.assert_not_awaited()
    marker.assert_awaited_once()


async def test_successful_news_read_does_not_create_an_unfenced_last_good_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.news.overview import NewsOverview, NewsSourcesOverview
    from src.domains.news.read_schemas import NewsPage

    last_good = AsyncMock(side_effect=AssertionError("unfenced copy"))
    write = AsyncMock()
    monkeypatch.setattr(section_outcomes, "_write_last_good", last_good)
    monkeypatch.setattr(section_outcomes, "_write_fenced", write)
    section = CardSection(
        status=CardStatus.OK,
        generated_at=NOW,
        data=NewsOverview(
            page=NewsPage(
                items=[],
                total=0,
                unread=0,
                unsearchable=0,
                untranslatable=0,
                unlabelled=0,
                set_aside=0,
                snapshot_at=NOW,
                language="fr",
                next_cursor=None,
                by_source={},
                by_translation={},
                selection_version="fixture",
            ),
            collection="active",
            sources=NewsSourcesOverview(
                total=1, paused=0, unavailable=0, unread=0, last_success_at=NOW
            ),
        ),
    )
    await section_outcomes.persist_live_outcome(
        "news",
        section,
        ttl=60,
        generation="0",
        keys=section_outcomes.section_keys(
            user_id=uuid4(), language="fr", section="news", cache_section="news"
        ),
    )
    last_good.assert_not_awaited()
    write.assert_awaited_once()


async def test_news_without_a_readable_fence_is_served_live_but_never_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write = AsyncMock(side_effect=AssertionError("a missing fence cannot authorize a cache write"))
    monkeypatch.setattr(section_outcomes, "_write_fenced", write)
    section = CardSection(status=CardStatus.EMPTY, generated_at=NOW)
    result, origin = await section_outcomes.persist_live_outcome(
        "news",
        section,
        ttl=60,
        generation=None,
        keys=section_outcomes.section_keys(
            user_id=uuid4(), language="fr", section="news", cache_section="news"
        ),
    )
    assert result is section and origin == section_outcomes.ORIGIN_LIVE
    write.assert_not_awaited()
