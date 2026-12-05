"""Every key of the agents' state reads in the person's language on the debug panel.

A node's inputs travel as an index of the state (``state_overview``), so any key of
``MessagesState`` can become a label of the panel's property sheet. A key the locales
do not name falls back to humanised English in every language, which reads as a
translation defect in five of them. The English locale is the reference here; the
six-locale parity gate (``scripts/i18n/validate_translations.py``) holds the other
five to it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest

from src.domains.agents.models import MessagesState
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def _labels() -> Mapping[str, object]:
    """The panel's field labels, as the English locale declares them."""
    path = Path(repo_root_or_skip()) / "apps" / "web" / "locales" / "en" / "translation.json"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    locale = json.loads(path.read_text(encoding="utf-8"))
    fields = locale["chat"]["debug_panel"]["observation"]["fields"]
    assert isinstance(fields, dict)
    return fields


def _unlabelled(keys: Iterable[str], labels: Mapping[str, object]) -> list[str]:
    """The keys no label names, sorted for a readable failure."""
    return sorted(key for key in keys if key not in labels)


def test_the_check_names_a_key_without_a_label() -> None:
    assert _unlabelled({"messages", "brand_new_key"}, {"messages": "Messages"}) == ["brand_new_key"]


def test_every_state_key_has_a_label_on_the_debug_panel() -> None:
    keys = MessagesState.__required_keys__ | MessagesState.__optional_keys__
    assert len(keys) > 50, "the state's keys were not read"
    missing = _unlabelled(keys, _labels())
    assert not missing, (
        "Label these state keys in the six apps/web/locales/*/translation.json "
        f"(chat.debug_panel.observation.fields): {missing}"
    )
