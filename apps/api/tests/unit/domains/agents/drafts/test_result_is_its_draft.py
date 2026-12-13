"""A result is the card its draft showed, its foot saying what happened (owner rule 2026-12-08).

« Header et corps du brouillon et de la confirmation doivent être homogènes
(prendre en référence le brouillon) ». Once a draft has run, the person reads
the card they approved: the same top (its icon, its title), the same sheet with
the same facts — and the line that said how long the approval held now says
what became of it, its icon in the outcome's colour. Read through the chat's own
doors on both surfaces: the draft's card (``render_confirmation_card``) and the
result's (``render_execution_result``).
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_html import CardSurface
from src.domains.agents.drafts.models import Draft, DraftAction, DraftType
from src.domains.agents.drafts.preview_renderer import render_confirmation_card
from src.domains.agents.drafts.result_renderer import render_execution_result
from tests.unit.domains.agents.application.cards.drafts import READER_ZONE, recorded

pytestmark = pytest.mark.unit

EMAIL: dict[str, Any] = {
    "to": "paul@example.org",
    "subject": "Réunion de lundi",
    "body": "Bonjour Paul,\n\nOn se voit lundi ?",
    "user_language": "fr",
    "user_timezone": READER_ZONE,
}
#: The skill switched off for the account, as the corpus recorded it.
SWITCH_OFF = {"after.skill_personal_state.enabled_for_user": False}

_TOP = re.compile(
    r'<div class="lia-card-top">.*?<div class="lia-card-top__title">.*?</div></div></div>'
)
_PAPER_OPEN = '<div class="lia-draft__paper">'
_ROW = re.compile(r'<div class="lia-d-row[^"]*">.*?</span></div>')
_OUTCOME = re.compile(
    r'<div class="lia-d-row lia-draft-outcome lia-draft-outcome--(?P<tone>[a-z]+)">'
    r'<span class="material-symbols-outlined">(?P<icon>[a-z_]+)</span>'
    r"<span>(?P<words>[^<]*)</span></div>$"
)


def _top(html: str) -> str:
    """The card's top: its icon and its title."""
    found = _TOP.search(html)
    assert found is not None, html
    return found.group(0)


def _sheet(html: str) -> str:
    """What the card's framed sheet holds."""
    start = html.index(_PAPER_OPEN) + len(_PAPER_OPEN)
    assert html.endswith("</div></div>"), html
    return html[start : -len("</div></div>")]


def _facts(sheet: str) -> str:
    """A sheet less its notes — the lines with no label: what it warned of, its foot."""
    return "".join(row for row in _ROW.findall(sheet) if "<strong>" in row)


def _record(status: str, message: str, draft_type: str, content: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": status,
        "message": message,
        "draft_type": draft_type,
        "action": DraftAction.CONFIRM.value,
        "data": {"_draft_content": content},
    }


def _application(status: str, message: str) -> tuple[str, str, dict[str, Any]]:
    content = recorded("skill_settings.update", SWITCH_OFF)
    draft = Draft(type=DraftType.APPLICATION_ACTION, content=content)
    card = render_confirmation_card(draft, "fr", READER_ZONE, CardSurface.CHAT)
    record = _record(status, message, DraftType.APPLICATION_ACTION.value, content)
    return card, render_execution_result(record, CardSurface.CHAT), record


class TestTheChatCard:
    def test_a_done_setting_wears_its_draft_s_top_and_facts(self) -> None:
        draft, result, _ = _application("success", "Compétence désactivée")
        assert _top(result) == _top(draft)
        sheet = _sheet(result)
        outcome = _OUTCOME.search(sheet)
        assert outcome is not None, sheet
        # The facts the person approved, in their order, then what became of them.
        assert sheet[: outcome.start()] == _facts(_sheet(draft))
        assert outcome.group("tone") == "success" and outcome.group("icon") == Icons.SUCCESS
        assert outcome.group("words") == "Compétence désactivée"

    def test_the_approval_s_foot_and_warnings_never_outlive_it(self) -> None:
        draft, result, _ = _application("success", "Compétence désactivée")
        assert "Valable jusqu" in draft and "Valable jusqu" not in result
        assert Icons.TIMER not in _sheet(result)

    @pytest.mark.parametrize(
        ("status", "tone", "icon"),
        [
            ("error", "error", Icons.ERROR),
            ("cancelled", "muted", Icons.BLOCK),
            # Waiting on the person (a page to open in their browser): the theme's colour.
            ("waiting", "pending", Icons.SCHEDULE),
        ],
    )
    def test_every_outcome_keeps_the_draft_s_card(self, status: str, tone: str, icon: str) -> None:
        draft, result, _ = _application(status, "La compétence est introuvable.")
        assert _top(result) == _top(draft)
        outcome = _OUTCOME.search(_sheet(result))
        assert outcome is not None and outcome.group("tone") == tone
        assert outcome.group("icon") == icon
        assert outcome.group("words") == "La compétence est introuvable."

    def test_an_outcome_quoting_a_source_is_drawn_as_data(self) -> None:
        _, result, _ = _application("error", "Refusé : <b>non</b> **gras**")
        outcome = _OUTCOME.search(_sheet(result))
        assert outcome is not None
        assert "<b>" not in result and "&lt;b&gt;non&lt;/b&gt;" in outcome.group("words")

    def test_a_sent_email_wears_its_draft_s_top_and_whole_sheet(self) -> None:
        draft = render_confirmation_card(
            Draft(type=DraftType.EMAIL, content=EMAIL), "fr", READER_ZONE, CardSurface.CHAT
        )
        result = render_execution_result(
            _record("success", "E-mail envoyé", DraftType.EMAIL.value, EMAIL), CardSurface.CHAT
        )
        assert _top(result) == _top(draft)
        sheet = _sheet(result)
        outcome = _OUTCOME.search(sheet)
        assert outcome is not None and outcome.group("words") == "E-mail envoyé"
        # Every line of its card, the body's paragraphs included.
        assert sheet[: outcome.start()] == _sheet(draft)

    def test_where_the_sent_thing_lives_follows_its_facts(self) -> None:
        record = _record("success", "E-mail envoyé", DraftType.EMAIL.value, EMAIL)
        record["data"]["html_link"] = "https://mail.example.org/thread/1"
        sheet = _sheet(render_execution_result(record, CardSurface.CHAT))
        outcome = _OUTCOME.search(sheet)
        assert outcome is not None
        assert sheet[: outcome.start()].endswith(
            '<span><a href="https://mail.example.org/thread/1" target="_blank" '
            'rel="noopener">Lien</a></span></div>'
        )

    def test_a_card_that_cannot_be_drawn_again_leaves_the_outcome_said(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Best-effort as the confirmation card is: an outcome is never lost to its card."""
        from src.domains.agents.drafts import preview_renderer

        def unreadable(*_: object) -> list[object]:
            raise KeyError("to")

        monkeypatch.setitem(preview_renderer._PREVIEW_RENDERERS, DraftType.EMAIL, unreadable)
        result = render_execution_result(
            _record("success", "E-mail envoyé", DraftType.EMAIL.value, EMAIL), CardSurface.CHAT
        )
        assert "lia-illus--green" in _top(result) and "E-mail envoyé" in _top(result)

    def test_a_result_with_no_draft_to_show_heads_with_its_outcome(self) -> None:
        result = render_execution_result(
            {"status": "error", "message": "Brouillon introuvable", "draft_type": "email"},
            CardSurface.CHAT,
        )
        assert "lia-illus--red" in _top(result) and "Brouillon introuvable" in _top(result)
        assert "lia-draft-outcome" not in result


class TestTheMarkdown:
    def test_a_done_setting_reads_as_its_draft_then_its_outcome(self) -> None:
        content = recorded("skill_settings.update", SWITCH_OFF)
        draft = render_confirmation_card(
            Draft(type=DraftType.APPLICATION_ACTION, content=content), "fr", READER_ZONE
        )
        result = render_execution_result(
            _record("success", "Compétence désactivée", DraftType.APPLICATION_ACTION.value, content)
        )
        draft_lines, result_lines = draft.split("\n"), result.split("\n")
        assert result_lines[0] == draft_lines[0]
        facts = [line for line in draft_lines[2:] if line.startswith("- **")]
        assert result_lines[2:] == [*facts, "- ✅ **Compétence désactivée**"]

    def test_a_sent_email_reads_as_its_draft_then_its_outcome(self) -> None:
        draft = render_confirmation_card(
            Draft(type=DraftType.EMAIL, content=EMAIL), "fr", READER_ZONE
        )
        result = render_execution_result(
            _record("success", "E-mail envoyé", DraftType.EMAIL.value, EMAIL)
        )
        assert result.startswith(draft)
        # After the body's paragraph, the outcome opens the list again.
        assert result.removeprefix(draft).lstrip("\n") == "- ✅ **E-mail envoyé**"
