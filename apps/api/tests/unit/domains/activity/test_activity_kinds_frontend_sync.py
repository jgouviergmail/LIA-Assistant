"""The activity timeline's kinds exist in two languages and must say the same thing.

The API declares the kinds (``activity/constants.ALL_ACTIVITY_KINDS``); the timeline
screen keeps its own list for the filter, an icon per kind and two labels per kind
(``apps/web/src/types/activity.ts``, ``ActivityTimeline.tsx``, the locale files). A
kind the API serves and the screen does not know is drawn with the warning glyph
under its raw key, and cannot be filtered on; one the screen alone knows is a filter
the API refuses.

The backend is the authority; this test holds the frontend copy to it. It reads the
TypeScript source and the English catalogue: the five other languages follow by the
strict key parity the i18n gate enforces.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.domains.activity.constants import ALL_ACTIVITY_KINDS
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def _web() -> Path:
    root = Path(repo_root_or_skip()) / "apps" / "web"
    if not root.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return root


def _declared_kinds() -> list[str]:
    """The ``ACTIVITY_KINDS`` tuple of the frontend, in its declared order."""
    source = (_web() / "src" / "types" / "activity.ts").read_text(encoding="utf-8")
    match = re.search(r"export const ACTIVITY_KINDS = \[(.*?)\] as const", source, re.S)
    assert match, "ACTIVITY_KINDS is not declared as an `as const` tuple"
    return re.findall(r"'([a-z_]+)'", match.group(1))


def _kinds_with_an_icon() -> set[str]:
    """The keys of the screen's ``KIND_ICONS`` table."""
    source = (_web() / "src" / "components" / "activity" / "ActivityTimeline.tsx").read_text(
        encoding="utf-8"
    )
    match = re.search(r"const KIND_ICONS: Record<string, LucideIcon> = \{(.*?)\};", source, re.S)
    assert match, "KIND_ICONS is not declared as a Record<string, LucideIcon> table"
    return set(re.findall(r"^\s*([a-z_]+):", match.group(1), re.M))


def _english_activity() -> dict[str, dict[str, str]]:
    catalogue = json.loads(
        (_web() / "locales" / "en" / "translation.json").read_text(encoding="utf-8")
    )
    activity: dict[str, dict[str, str]] = catalogue["activity"]
    return activity


class TestTheScreenKnowsEveryKindTheApiServes:
    def test_the_filter_lists_the_api_kinds_in_the_api_order(self) -> None:
        assert _declared_kinds() == list(ALL_ACTIVITY_KINDS)

    def test_every_kind_has_its_icon_and_no_icon_is_orphaned(self) -> None:
        assert _kinds_with_an_icon() == set(ALL_ACTIVITY_KINDS)

    def test_every_kind_has_its_row_label_and_its_counted_label(self) -> None:
        activity = _english_activity()
        assert set(activity["rows"]) == set(ALL_ACTIVITY_KINDS)
        assert set(activity["kinds"]) == {
            f"{kind}_{plural}" for kind in ALL_ACTIVITY_KINDS for plural in ("one", "other")
        }
