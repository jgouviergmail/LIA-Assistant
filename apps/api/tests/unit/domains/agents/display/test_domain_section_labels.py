"""Every domain a card can be drawn for has a translated section title, and its icon.

An answer's cards stand under a title per domain (``HtmlRenderer._get_domain_label``).
A domain missing from the labels fell back, in silence, on its key capitalised:
measured 2026-12-12, nine renderable domains read « News_articles », « Locations »,
« Sms_messages »… in every language (owner rule: a title always carries an icon).
"""

from __future__ import annotations

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_cards import CARD_SECTION_LABELS
from src.core.i18n_v3 import _DOMAIN_SECTION_LABELS
from src.domains.agents.display.html_renderer import HtmlRenderer

pytestmark = pytest.mark.unit

_RENDERER = HtmlRenderer()
_DOMAINS = sorted(_RENDERER._components)


def test_the_renderer_knows_its_domains() -> None:
    assert {"emails", "news_articles", "locations", "sms_messages"} <= set(_DOMAINS)


@pytest.mark.parametrize("domain", _DOMAINS)
def test_every_renderable_domain_has_a_title_in_every_language(domain: str) -> None:
    if domain in CARD_SECTION_LABELS:
        return
    assert set(_DOMAIN_SECTION_LABELS.get(domain, {})) == set(SUPPORTED_LANGUAGES), domain


@pytest.mark.parametrize("domain", _DOMAINS)
def test_every_section_title_carries_its_icon(domain: str) -> None:
    for language in SUPPORTED_LANGUAGES:
        title = _RENDERER._get_domain_label(domain, language)
        assert "material-symbols" in title, (domain, language)
        assert "_" not in title.rsplit("</span>", 1)[-1], (domain, language, title)
