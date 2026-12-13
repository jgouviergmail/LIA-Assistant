"""The chat draws a draft as a ``lia-card``; a ticket keeps the Markdown (ADR-289).

Same description, two forms. The HTML form uses the classes the data cards
already use (the stylesheet knows them, the sanitiser lets them through),
escapes every value, turns a body's paragraphs into breaks, and is ONE line
so it streams as one chunk. Which form a surface gets is decided by the run's
origin: a ticket run (out-of-turn origin set) renders no markup.
"""

from __future__ import annotations

import re
from dataclasses import replace
from unittest.mock import patch

import pytest

from src.core.constants import RESPONSE_DISPLAY_MODE_MARKDOWN
from src.domains.agents.api.run_origin import (
    AnswerSurface,
    RunOrigin,
    answer_surface_ctx,
    out_of_turn_origin_ctx,
)
from src.domains.agents.display.icons import Icons
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.agents.drafts.card_html import (
    _MARK_ICONS,
    _ROW_ICONS,
    CardSurface,
    card_surface,
    to_html_card,
)
from src.domains.agents.drafts.card_spec import Block, CardSpec, Note, Row, to_markdown_lines
from src.domains.agents.drafts.display import DRAFT_DISPLAY_REGISTRY
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.preview_renderer import render_confirmation_card
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

EMAIL = {
    "to": "paul@example.org",
    "subject": "Réunion <lundi> & co",
    "body": "Bonjour Paul,\n\nOn se voit lundi ?",
}


def _spec() -> CardSpec:
    return CardSpec(
        emoji="📧",
        title="Réunion <lundi> & co",
        separator=" : ",
        lines=(
            Row("Destinataire", "paul@example.org", key="to"),
            Note("a | b"),
            Block("Message", "Bonjour Paul,\n\nOn se voit lundi ?", key="body", emoji="💬"),
        ),
        icon="mail",
    )


class TestTheHtmlForm:
    def test_it_is_a_card_headed_by_the_icon_and_the_title(self) -> None:
        # The emoji heads the Markdown form; the chat draws an icon, which
        # follows the person's icon style (owner request 2026-11-24).
        html = to_html_card(_spec())
        assert html.startswith('<div class="lia-card lia-draft">')
        assert 'class="lia-card-top__title"' in html
        assert "Réunion &lt;lundi&gt; &amp; co" in html
        assert '<span class="material-symbols-outlined">mail</span>' in html
        assert "📧" not in html and "💬" not in html

    def test_a_card_described_without_an_icon_still_wears_one(self) -> None:
        html = to_html_card(replace(_spec(), icon=""))
        assert (
            '<div class="lia-illus lia-illus--indigo">'
            '<span class="material-symbols-outlined">info</span></div>'
        ) in html

    def test_a_block_wears_its_field_icon_and_the_markdown_keeps_its_emoji(self) -> None:
        html = to_html_card(_spec())
        assert '<span class="material-symbols-outlined">description</span>' in html
        block = Block("Message", "x", key="body", emoji="💬")
        assert "**💬 Message**" in to_markdown_lines([block], " : ")[0]

    def test_a_row_is_an_iconed_detail_row(self) -> None:
        html = to_html_card(_spec())
        assert (
            '<div class="lia-d-row"><span class="material-symbols-outlined">person</span>'
            "<span><strong>Destinataire</strong> : paul@example.org</span></div>"
        ) in html

    def test_a_note_is_a_row_without_a_label(self) -> None:
        html = to_html_card(_spec())
        assert '<div class="lia-d-row"><span>a | b</span></div>' in html

    def test_a_block_is_a_section_over_a_description_block(self) -> None:
        html = to_html_card(_spec())
        assert 'class="lia-sec__label"' in html and "Message" in html
        assert '<div class="lia-desc-block">Bonjour Paul,<br><br>On se voit lundi ?</div>' in html

    def test_every_value_is_escaped(self) -> None:
        spec = CardSpec("📧", "t", " : ", (Row("À", "<b>x</b>", key="to"),))
        html = to_html_card(spec)
        assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html

    def test_the_card_is_one_line(self) -> None:
        html = to_html_card(_spec())
        assert "\n" not in html and "\r" not in html

    @pytest.mark.parametrize("ending", ["\r", "\r\r\n", "\u2028", "\x85", "\f"])
    def test_no_line_ending_in_a_value_breaks_the_card(self, ending: str) -> None:
        """A bare carriage return is a line ending to the chat's Markdown
        parser: two of them ended the card's HTML and the rest of the card was
        read as Markdown, an image loaded (review 14)."""
        body = f"Bonjour{ending}{ending}![x](https://evil.example/p.png)"
        spec = CardSpec(
            "📧",
            f"titre{ending}{ending}fin",
            " : ",
            (Row("Objet", f"a{ending}b"), Note(f"n{ending}o"), Block("Message", body)),
        )

        html = to_html_card(spec)

        assert not any(char in html for char in "\r\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")
        assert "Bonjour<br>" in html and "<br>![x](https://evil.example/p.png)</div>" in html

    def test_a_result_s_headline_is_one_line(self) -> None:
        """An event summary « Point\\n\\n![x](…) » became the card's title."""
        from src.domains.agents.drafts.card_html import to_html_result
        from src.domains.agents.drafts.card_spec import ResultSpec

        spec = ResultSpec("📅", "✅", "Point\n\n!&#91;x&#93;", " : ", (), ())

        html = to_html_result(spec)

        assert "\n" not in html and "Point ![x]" in html

    def test_a_row_key_without_an_icon_still_draws(self) -> None:
        spec = CardSpec("📧", "t", " : ", (Row("Chose", "v", key="no_such_key"),))
        html = to_html_card(spec)
        assert "<strong>Chose</strong> : v" in html

    def test_a_link_is_drawn_as_a_link(self) -> None:
        """The Markdown link travelled as text and the card showed its brackets."""
        spec = CardSpec("✅", "t", " : ", (Note("Lien", href="https://e.example/a", emoji="🔗"),))

        # The link wears the link icon; the emoji is the Markdown form's.
        assert (
            '<span class="material-symbols-outlined">link</span>'
            '<span><a href="https://e.example/a" target="_blank" rel="noopener">Lien</a></span>'
            in to_html_card(spec)
        )
        assert "🔗" not in to_html_card(spec)

    def test_an_unsafe_address_draws_no_link(self) -> None:
        spec = CardSpec("✅", "t", " : ", (Note("x", href="javascript:alert(1)"),))

        assert "<a " not in to_html_card(spec)

    def test_the_values_are_the_ones_the_markdown_form_shows(self) -> None:
        """Spelled and folded the same way, then escaped: the two forms agree."""
        spec = CardSpec(
            "📧",
            "t",
            " : ",
            (
                Row("Objet", chr(0x200B) * 2),
                Note("a\nb"),
                Block("Message", "x" + chr(0x202E) + "y\nz"),
            ),
        )

        html = to_html_card(spec)

        assert "<strong>Objet</strong> : ⟨U+200B×2⟩" in html
        assert "<span>a b</span>" in html
        assert "x⟨U+202E⟩y<br>z" in html


class TestTheSurface:
    def test_the_chat_gets_the_card(self) -> None:
        assert card_surface() is CardSurface.CHAT
        html = render_confirmation_card(
            Draft(type=DraftType.EMAIL, content=EMAIL),
            "fr",
            "Europe/Paris",
            surface=CardSurface.CHAT,
        )
        assert html.startswith('<div class="lia-card lia-draft">')

    def test_a_ticket_run_gets_the_markdown(self) -> None:
        origin = RunOrigin(kind="workboard", ticket_id="t-1", run_id="r-1")
        token = out_of_turn_origin_ctx.set(origin)
        try:
            assert card_surface() is CardSurface.PLAIN
            card = render_confirmation_card(
                Draft(type=DraftType.EMAIL, content=EMAIL),
                "fr",
                "Europe/Paris",
                surface=card_surface(),
            )
        finally:
            out_of_turn_origin_ctx.reset(token)
        # The subject is data, drawn as itself; the ticket reads it whole.
        assert card.startswith("📧 **Réunion &#60;lundi&#62; & co**\n\n- **Destinataire**")
        assert markdown_to_plain_text(card).startswith("📧 Réunion <lundi> & co\n\n• Destinataire")

    def test_a_relayed_phone_call_gets_the_card(self) -> None:
        """A relayed phone turn (ADR-290) is an out-of-turn run whose rows are
        VISIBLE in the chat: its drafts are drawn as the chat draws them. Only a
        HIDDEN origin (a ticket) renders the Markdown."""
        origin = RunOrigin(kind="phone_call", ticket_id="c-1", run_id="r-1", hidden=False)
        token = out_of_turn_origin_ctx.set(origin)
        try:
            assert card_surface() is CardSurface.CHAT
        finally:
            out_of_turn_origin_ctx.reset(token)

    def test_a_channel_run_gets_the_markdown(self) -> None:
        """Telegram strips every card from the first ``<div`` (channels formatter):
        a card there would truncate the question and empty the result."""
        token = answer_surface_ctx.set(AnswerSurface.TELEGRAM)
        try:
            assert card_surface() is CardSurface.PLAIN
        finally:
            answer_surface_ctx.reset(token)
        assert card_surface() is CardSurface.CHAT

    def test_a_markdown_display_mode_gets_the_markdown(self) -> None:
        """A person who chose the markdown rendering asked for text."""
        with patch(
            "src.domains.agents.drafts.card_html.runtime_display_mode",
            return_value=RESPONSE_DISPLAY_MODE_MARKDOWN,
        ):
            assert card_surface() is CardSurface.PLAIN

    @pytest.mark.parametrize("display_mode", ["cards", "html", "html_cards"])
    def test_rich_display_modes_keep_the_approval_card(self, display_mode: str) -> None:
        with patch(
            "src.domains.agents.drafts.card_html.runtime_display_mode", return_value=display_mode
        ):
            assert card_surface() is CardSurface.CHAT

    def test_the_default_is_the_markdown(self) -> None:
        card = render_confirmation_card(Draft(type=DraftType.EMAIL, content=EMAIL), "fr")
        assert card.startswith("📧 **")


class TestTheIconsFollowThePersonsStyle:
    """Every icon the HTML form draws is one the chat redraws in the person's icon style.

    The chat's facade (``material-symbol-icons.ts``) gives a known Material
    Symbols name the artwork of the style the person chose; an unknown name
    keeps the font's glyph, beside cards drawn in that style.
    """

    def test_every_icon_the_form_can_draw_is_known_to_the_chat(self) -> None:
        source = (
            repo_root_or_skip() / "apps/web/src/components/chat/material-symbol-icons.ts"
        ).read_text(encoding="utf-8")
        known = set(re.findall(r"^\s*'?([a-z_0-9]+)'?:", source, re.MULTILINE))
        assert len(known) > 100
        drawn = (
            {config.icon for config in DRAFT_DISPLAY_REGISTRY.values()}
            | set(_MARK_ICONS.values())
            | set(_ROW_ICONS.values())
            | {Icons.LINK, Icons.DESCRIPTION, Icons.INFO}
        )
        assert drawn - known == set()

    def test_every_draft_type_declares_its_own_icon(self) -> None:
        assert set(DRAFT_DISPLAY_REGISTRY) == set(DraftType)
        assert all(config.icon.strip() for config in DRAFT_DISPLAY_REGISTRY.values())
