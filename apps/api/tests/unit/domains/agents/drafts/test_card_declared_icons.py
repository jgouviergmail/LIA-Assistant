"""A line may declare its own icon, and a card with nothing to list draws no sheet.

Two facts of the ``lia-card`` form an application card relies on (ADR-410): its
rows are not named by a ``DRAFT_PREVIEW_LABELS`` key, so they say their icon
themselves; and a result that states its outcome and nothing else must not
leave an empty framed sheet under its headline (measured in the browser,
2026-12-08: 25 px of padding under a dashed rule).
"""

from __future__ import annotations

import pytest

from src.domains.agents.drafts.card_html import to_html_card, to_html_result
from src.domains.agents.drafts.card_spec import Block, CardSpec, Note, ResultSpec, Row

pytestmark = pytest.mark.unit


def _symbol(name: str) -> str:
    return f'<span class="material-symbols-outlined">{name}</span>'


def _card(*lines: Row | Note | Block) -> str:
    return to_html_card(
        CardSpec(emoji="", title="Title", separator=": ", lines=lines, icon="alarm")
    )


def test_a_row_that_declares_its_icon_wears_it() -> None:
    assert _symbol("schedule") in _card(Row("When", "Monday", icon="schedule"))


def test_a_declared_icon_wins_over_the_one_its_key_names() -> None:
    html = _card(Row("When", "Monday", key="date", icon="schedule"))
    assert _symbol("schedule") in html and _symbol("calendar_month") not in html


def test_a_note_that_declares_its_icon_wears_it() -> None:
    assert _symbol("warning") in _card(Note("This cannot be undone.", icon="warning"))


def test_a_block_that_declares_its_icon_heads_its_section_with_it() -> None:
    assert _symbol("notifications") in _card(
        Block("Reminder", "Call\nthe dentist", icon="notifications")
    )


def test_a_result_with_nothing_to_list_draws_no_empty_sheet() -> None:
    html = to_html_result(ResultSpec("", "✅", "Done", ": ", (), ()))
    assert "lia-draft__paper" not in html and "Done" in html


def test_a_card_with_nothing_to_list_draws_no_empty_sheet() -> None:
    assert "lia-draft__paper" not in _card()
