"""Archived series cards retain typed links, facts and dated rather than current offers."""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.i18n_media_cards import media_card_label
from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.film_card import FilmCard
from src.domains.agents.display.components.media_facts import runtime_text
from src.domains.agents.display.components.stream_facts import work_domain
from src.domains.agents.media.stream_payloads import detail_payload, work_item
from src.domains.agents.nodes.response_node import generate_html_for_registry
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import Availability, StreamWork, WatchOffer
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("language", ["en", "fr", "de", "es", "it", "zh-CN"])
def test_series_card_keeps_episode_fact_and_dated_offers(language: str) -> None:
    now = datetime.now(UTC)
    ref = WorkRef(kind="tv", tmdb_id=42)
    work = StreamWork(
        ref=ref,
        title="<script>Title</script>",
        availability=Availability(
            ref=ref,
            country="IT",
            observed_at=now - timedelta(hours=2),
            expires_at=now - timedelta(hours=1),
            offers=(
                WatchOffer(
                    provider_id=8, provider_name="Netflix <unsafe>", monetization="flatrate"
                ),
                WatchOffer(provider_id=9, provider_name="Store", monetization="rent"),
            ),
        ),
    )
    payload = detail_payload(
        WorkDetail(work=work, episode_runtime_minutes=48, seasons=2, episodes=8), country="IT"
    )
    item = work_item(payload, ref, "get_series_details_tool")
    html = generate_html_for_registry(
        {item.id: item.model_dump(mode="json")},
        user_language=language,
        user_timezone="Europe/Rome",
    )
    assert "<script>" not in html and "<unsafe>" not in html
    assert "kind=tv&amp;work=42&amp;country=IT" in html
    assert media_card_label("stream_subscription", language) in html
    assert media_card_label("stream_rental", language) in html
    assert (
        media_card_label("series_episode_runtime", language, duration=runtime_text(48, language))
        in html
    )
    assert work_domain(payload) == "series"
    assert "Store" in html and "Netflix" in html


def test_offer_unavailable_does_not_render_empty_or_available_claim() -> None:
    work = StreamWork(ref=WorkRef(kind="tv", tmdb_id=42), title="Series")
    payload = detail_payload(WorkDetail(work=work, availability_unavailable=True), country="FR")
    html = FilmCard().render(payload, RenderContext(language="en"))
    assert media_card_label("stream_unknown", "en") in html
    assert "0 min" not in html


@pytest.mark.parametrize("language,locale", [("en-US", "en"), ("zh-CN", "zh"), ("fr-FR", "fr")])
def test_native_link_uses_frontend_locale(language: str, locale: str) -> None:
    work = StreamWork(ref=WorkRef(kind="tv", tmdb_id=42), title="Series")
    html = FilmCard().render(
        detail_payload(WorkDetail(work=work), country="IT"), RenderContext(language=language)
    )
    assert f'href="/{locale}/dashboard/media?' in html
