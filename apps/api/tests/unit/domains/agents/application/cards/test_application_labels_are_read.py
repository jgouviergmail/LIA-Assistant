"""Every ``application_*`` word of the draft cards is read (ADR-410).

The former generic card read some three hundred of these words, and they outlived
it. A word is read when a declared card names it (a fact, a consequence), when a
flat card builds it from a setting's name (``application_field_<setting>`` for the
flat operations' fields), or when a source outside the i18n tables spells it. A
word nobody reads is translated six times for nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

import pytest

from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS
from src.domains.agents.application.cards.engine import SETTING_LABEL_PREFIX
from src.domains.agents.application.cards.registry import OPERATION_VIEWS
from src.domains.agents.application.registry import APPLICATION_OPERATIONS

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[6] / "src"
_PREFIX = "application_"


def _read_by_cards() -> set[str]:
    read: set[str] = set()
    for operation, view in OPERATION_VIEWS.items():
        facts = (*view.facts, *view.returned)
        read |= {fact.label for fact in facts} | {item.label for item in view.consequences}
        if view.flat:
            fields = APPLICATION_OPERATIONS.get(operation).input_model.model_fields
            read |= {f"{SETTING_LABEL_PREFIX}{name}" for name in fields}
    return read


def _spelled_in_sources() -> str:
    """Every source outside the i18n tables, where a word may be named by its key."""
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in _SRC.rglob("*.py")
        if not path.name.startswith("i18n_") and "__pycache__" not in path.parts
    )


def _unread(keys: Iterable[str], read: set[str], sources: str) -> list[str]:
    return sorted(
        key
        for key in keys
        if key.startswith(_PREFIX)
        and key not in read
        and not re.search(rf"[\"']{re.escape(key)}[\"']", sources)
    )


def test_every_application_word_is_read() -> None:
    assert _unread(DRAFT_PREVIEW_LABELS["en"], _read_by_cards(), _spelled_in_sources()) == []


def test_a_word_nobody_reads_is_named() -> None:
    """The check sees a word the former card alone would have read."""
    keys = [*DRAFT_PREVIEW_LABELS["en"], "application_former_card_note"]
    assert _unread(keys, _read_by_cards(), _spelled_in_sources()) == [
        "application_former_card_note"
    ]
