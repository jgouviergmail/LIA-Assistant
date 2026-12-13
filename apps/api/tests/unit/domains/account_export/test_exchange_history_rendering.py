"""The readable export of the exchange history (ADR-416): who said it, when, the words.

The history outlives the discussions the archive exports beside it, so the account's
export is where a person reads everything LIA still keeps of what was said.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_account_export import EXPORT_SECTION_HEADINGS, EXPORT_SPEAKERS
from src.core.i18n_drafts import label_separator
from src.domains.account_export.builder import _MARKDOWN_RENDERERS, _table_query
from src.domains.conversations.exchange_history_models import ExchangeAuthor

pytestmark = pytest.mark.unit

_render = _MARKDOWN_RENDERERS["exchange_history"]


def _said(author: str, words: str, written_at: str) -> dict[str, object]:
    return {"author": author, "words": words, "written_at": written_at, "kind": None}


@pytest.mark.parametrize("language", ["fr", "en", "zh-CN"])
def test_each_exchange_opens_on_who_said_it_and_when(language: str) -> None:
    rows = [
        _said("person", "When is the next train?", "2026-12-01T08:00:00+00:00"),
        _said("lia", "At **14:05**.", "2026-12-01T08:00:07+00:00"),
    ]

    rendered = _render(rows, language)

    separator = label_separator(language).rstrip()
    speakers = EXPORT_SPEAKERS[language]
    assert rendered.startswith(f"# {EXPORT_SECTION_HEADINGS[language]['exchanges']}\n")
    assert f"**{speakers['user']}** (2026-12-01T08:00:00+00:00){separator}\n" in rendered
    assert f"**{speakers['assistant']}** (2026-12-01T08:00:07+00:00){separator}\n" in rendered
    assert rendered.index("When is the next train?") < rendered.index("At **14:05**.")
    assert not any(line.endswith(" ") for line in rendered.splitlines())


def test_every_author_the_history_stores_has_a_speaker() -> None:
    """An author added to the history without a name here would be exported as a code."""
    for author in ExchangeAuthor:
        rendered = _render([_said(author.value, "Said", "2026-12-01T08:00:00+00:00")], "en")
        assert f"**{author.value}**" not in rendered, author


def test_the_section_is_titled_in_every_language() -> None:
    assert set(SUPPORTED_LANGUAGES) == {
        language for language, headings in EXPORT_SECTION_HEADINGS.items() if headings["exchanges"]
    }


def test_an_exchange_is_exported_in_the_order_it_was_said() -> None:
    ordered = str(_table_query("exchange_history", uuid4()))

    assert "ORDER BY exchange_history.written_at, exchange_history.id" in ordered
