"""Effect labels retain the work namespace even when film and series IDs collide."""

import pytest

from src.domains.agents.effects.label_targets import publishing_label_items
from src.domains.agents.effects.labels import build_effect_label

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("keep", [False, True])
@pytest.mark.parametrize(
    "kind,tool,title",
    [
        ("movie", "update_watchlist_tool", "Film"),
        ("tv", "update_series_watchlist_tool", "Series"),
    ],
)
def test_effect_names_the_work_its_tool_changed(
    reverse: bool, keep: bool, kind: str, tool: str, title: str
) -> None:
    # Legacy film carriers (including a broadcast's nested film) have no kind.
    entries = [
        (
            "broadcast",
            {"payload": {"title": "Programme", "film": {"tmdb_id": 42, "title": "Film"}}},
        ),
        ("series", {"payload": {"kind": "tv", "tmdb_id": 42, "title": "Series"}}),
    ]
    if reverse:
        entries.reverse()
    with publishing_label_items(dict(entries)):
        label = build_effect_label(tool, {"tmdb_id": 42, "keep": keep})
    suffix = "kept" if keep else "removed"
    assert label == {
        "i18n_key": f"effects.labels.{tool}_{suffix}_named",
        "values": {"target": title},
    }


def test_series_never_borrows_a_legacy_film_title() -> None:
    with publishing_label_items({"film": {"payload": {"tmdb_id": 42, "title": "Film"}}}):
        label = build_effect_label("update_series_watchlist_tool", {"tmdb_id": 42, "keep": True})
    assert label == {"i18n_key": "effects.labels.update_series_watchlist_tool_kept", "values": {}}
