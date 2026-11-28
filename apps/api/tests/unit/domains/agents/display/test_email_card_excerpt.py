"""A received excerpt is read whole once: on the card, or in its fold when cut.

The card shows the excerpt whole up to ``HTML_EMAIL_SNIPPET_MAX_CHARS`` (its line
is never clamped); below that length the fold repeating it said it twice (owner
request 2026-11-24). A longer excerpt is cut on the card, so its whole text stays
reachable in the fold, unless the complete body there already holds it.
"""

from html import unescape

import pytest

from src.core.config import settings
from src.core.constants import HTML_EMAIL_SNIPPET_MAX_CHARS
from src.core.i18n_cards import card_label
from src.domains.agents.display.components.base import RenderContext, escape_html
from src.domains.agents.display.components.email_card import EmailCard

pytestmark = pytest.mark.unit

#: An excerpt longer than the card shows, its last words beyond the cut.
LONG = "Opening words. " * 20 + "RECEIVED_FACT"

BODIES = [
    ({}, True),
    ({"body": ""}, True),
    ({"body": "A different complete message."}, True),
    ({"body": f"Before {LONG} after."}, False),
    ({"bodyPreview": f"Before {LONG} after."}, False),
    ({"bodyPreview": "A different provider body preview."}, True),
    ({"body": f"<script>{LONG}</script><p>Visible body.</p>"}, True),
]
BODY_IDS = [
    "absent",
    "empty",
    "distinct",
    "included",
    "preview-included",
    "preview-distinct",
    "hidden-in-html",
]


@pytest.mark.parametrize("body_fields", [fields for fields, _ in BODIES], ids=BODY_IDS)
def test_a_short_excerpt_is_read_whole_on_the_card_and_not_repeated(
    body_fields: dict[str, object],
) -> None:
    out = EmailCard().render(
        {"subject": "Message", "snippet": "SHORT_FACT", **body_fields},
        RenderContext(language="en"),
    )
    # With no body, the excerpt was the fold's only content: no fold at all.
    front, _, details = out.partition("<details")
    assert 'class="lia-email__snippet">SHORT_FACT<' in front
    assert card_label("excerpt", "en") not in details
    assert "SHORT_FACT" not in details
    assert "<script>" not in out


@pytest.mark.parametrize(("body_fields", "has_excerpt"), BODIES, ids=BODY_IDS)
def test_a_cut_excerpt_is_reachable_whole_unless_the_body_holds_it(
    body_fields: dict[str, object], has_excerpt: bool
) -> None:
    assert len(LONG) > HTML_EMAIL_SNIPPET_MAX_CHARS
    out = EmailCard().render(
        {"subject": "Message", "snippet": LONG, **body_fields},
        RenderContext(language="en"),
    )
    front, separator, details = out.partition("<details")
    assert 'class="lia-email__snippet"' in front
    assert "RECEIVED_FACT" not in front
    assert separator and "RECEIVED_FACT" in details
    assert (card_label("excerpt", "en") in details) is has_excerpt
    assert details.count("RECEIVED_FACT") == 1
    assert "<script>" not in out


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_an_excerpt_keeps_its_literal_html_characters(language: str) -> None:
    short = 'Budget < 10 € & "no extra" <b>literal words</b>.'
    cut = short + " " + "More received words. " * 12
    for snippet, where in ((short, "front"), (cut, "details")):
        out = EmailCard().render(
            {"subject": "Message", "body": "Another fact.", "snippet": snippet},
            RenderContext(language=language),
        )
        front, _, details = out.partition("<details")
        shown = front if where == "front" else details
        assert short in unescape(shown)
        assert escape_html(short) in shown
        assert "<b>literal words</b>" not in out
    assert escape_html(card_label("excerpt", language)) in details


def test_excerpt_already_visible_from_html_body_is_not_duplicated() -> None:
    out = EmailCard().render(
        {"body": "<p>Budget &lt; 10 € &amp; no extra.</p>", "snippet": "Budget < 10 € & no extra."},
        RenderContext(language="en"),
    )
    details = out.partition("<details")[2]
    assert "Budget < 10 € & no extra." in unescape(details)
    assert card_label("excerpt", "en") not in details


def test_full_body_disclosure_already_keeps_a_snippet_beyond_its_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "emails_body_max_length", 50)
    out = EmailCard().render(
        {"body": "Earlier text. " * 15 + "LAST_RECEIVED_FACT", "snippet": "LAST_RECEIVED_FACT"},
        RenderContext(language="en"),
    )
    details = out.partition("<details")[2]
    assert "LAST_RECEIVED_FACT" in details
    assert card_label("full_message", "en") in details
    assert card_label("excerpt", "en") not in details


@pytest.mark.parametrize("snippet", ["", None])
def test_absent_excerpt_adds_no_empty_disclosure(snippet: str | None) -> None:
    out = EmailCard().render(
        {"subject": "Message", "snippet": snippet}, RenderContext(language="en")
    )
    assert 'class="lia-email__snippet"' not in out
    assert "<details" not in out
