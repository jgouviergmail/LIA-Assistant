"""Every source a settings screen lists wears a mark of its own.

A screen draws each source the API publishes with the icon its own table gives it, and a
neutral glyph otherwise — so a source added on the API alone is drawn, named, and looks like
nothing in particular. It happened: the board and the learned habits both wore the glyph of
« Interests » on the heartbeat's switches, three rows under one mark, until somebody looked.

TypeScript cannot import a Python registry: the API owns each vocabulary, so the API is
where the screen's table is held to it (the ``test_news_category_frontend_sync`` precedent).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.domains.heartbeat.source_policy import HEARTBEAT_SOURCE_KEYS
from src.domains.radio.personal import PersonalSource
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

_TABLE = re.compile(r"const SOURCE_ICONS: Record<string, LucideIcon> = \{(.*?)\n\};", re.S)
_ENTRY = re.compile(r"^\s*([a-z_]+):\s*[A-Z]\w*,\s*$", re.M)

#: screen file (under apps/web/src) -> the sources the API publishes to it.
SCREENS: dict[str, frozenset[str]] = {
    "components/settings/HeartbeatSourceSwitches.tsx": frozenset(HEARTBEAT_SOURCE_KEYS),
    "components/radio/settings/RadioSourceFields.tsx": frozenset(
        source.value for source in PersonalSource
    ),
}


def icon_keys(source: str) -> set[str]:
    """The sources a screen's icon table gives a mark to.

    Args:
        source: The screen's TypeScript.

    Returns:
        The table's keys.
    """
    table = _TABLE.search(source)
    assert table, "the screen no longer declares SOURCE_ICONS as a Record<string, LucideIcon>"
    return set(_ENTRY.findall(table.group(1)))


def _screen(relative: str) -> str:
    path = Path(repo_root_or_skip()) / "apps" / "web" / "src" / relative
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("relative", sorted(SCREENS))
def test_every_published_source_has_a_mark_and_no_mark_outlives_its_source(relative: str) -> None:
    drawn = icon_keys(_screen(relative))
    published = SCREENS[relative]

    assert drawn, f"{relative}: no entry was read from its icon table"
    assert (
        not published - drawn
    ), f"{relative}: sources drawn with the neutral glyph: {sorted(published - drawn)}"
    assert (
        not drawn - published
    ), f"{relative}: marks for sources the API no longer publishes: {sorted(drawn - published)}"


def test_the_reader_sees_a_source_left_without_a_mark() -> None:
    """Proven on a table that lacks one: a guard that reads nothing guards nothing."""
    table = """
const SOURCE_ICONS: Record<string, LucideIcon> = {
  calendar: Calendar,
  // A comment between two entries is not an entry.
  health_signals: Heart,
};
"""

    assert icon_keys(table) == {"calendar", "health_signals"}
    assert {"calendar", "media"} - icon_keys(table) == {"media"}
