"""A news card names its family, as every card does (ADR-332 amendment of 2026-12-12).

The material of each family (its paper's texture, its pictures) is chosen on the
browser by the card's family class: a card that carried only ``lia-card`` could
wear no material of its own, and the shell guard could not hold it to the rules.
"""

from __future__ import annotations

import re
from uuid import uuid4

import pytest

from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.news_article_card import NewsArticleCard
from src.domains.agents.news.references import encode_ref
from src.domains.news.translation.schemas import NewsContentRef

pytestmark = pytest.mark.unit


def _card_classes(rendered: str) -> list[str]:
    match = re.search(r'<div class="([^"]*\blia-card\b[^"]*)"', rendered)
    assert match is not None, rendered
    return match.group(1).split()


@pytest.mark.parametrize("translation", ["ready", "pending"])
def test_the_news_card_carries_its_family_class(translation: str) -> None:
    data = {
        "id": encode_ref(NewsContentRef(saved_id=uuid4())),
        "title": "A new tram line",
        "source_label": "Daily paper",
        "translation": translation,
        "published_at": "2026-12-11",
        "language": "en",
    }

    classes = _card_classes(NewsArticleCard().render(data, RenderContext(language="en")))

    assert classes[:2] == ["lia-card", "lia-news"]
