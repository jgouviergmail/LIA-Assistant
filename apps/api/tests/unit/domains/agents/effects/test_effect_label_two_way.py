"""A two-way act says which way it went (ADR-263 amendment 2026-11-27).

``update_watchlist_tool(tmdb_id, keep)`` keeps a film or takes it out, and its call says
which. A register line reading « watch list updated » would withhold a fact the call
carries: the routine switch is worded both ways only because ITS call does not know the
way (it inverts the state it observes). So the wording is chosen from the argument, and
a call that does not say the way keeps the wording that says neither — never a guess.

The film is named when the turn showed it (ADR-367). Its call carries TMDB's NUMBER:
matched against every id field of every published item, a bare number could name
another kind of item, so the film is looked up under its own field.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from src.core.i18n_effects import EFFECT_LABELS, render_effect_label
from src.domains.agents.effects.label_targets import publishing_label_items
from src.domains.agents.effects.labels import (
    _NAMED_VARIANTS,
    _WAY_VARIANTS,
    EFFECT_LABEL_BUILDERS,
    build_effect_label,
)

pytestmark = [pytest.mark.unit]

WATCHLIST = "effects.labels.update_watchlist_tool"
READ_STATE = "effects.labels.set_email_read_state_tool"

#: What the turn showed: a film as ``film_payload`` builds it, and a task whose own id
#: happens to be the film's TMDB number.
SHOWN: dict[str, Any] = {
    "task_27205": {
        "id": "task_27205",
        "payload": {"id": 27205, "task_id": 27205, "title": "Appeler le garage"},
        "meta": {"domain": "tasks"},
    },
    "film_27205": {
        "id": "film_27205",
        "payload": {"id": "film_27205", "tmdb_id": 27205, "title": "Inception", "year": 2010},
        "meta": {"domain": "films"},
    },
}


class TestTheWatchListSaysWhichWay:
    @pytest.mark.parametrize(
        ("keep", "key"), [(True, f"{WATCHLIST}_kept"), (False, f"{WATCHLIST}_removed")]
    )
    def test_a_film_the_turn_never_showed_is_not_named(self, keep: bool, key: str) -> None:
        """Its call carries a number: a register line never shows « 27205 »."""
        label = build_effect_label("update_watchlist_tool", {"tmdb_id": 27205, "keep": keep})
        assert label == {"i18n_key": key, "values": {}}

    @pytest.mark.parametrize(
        ("keep", "key"),
        [(True, f"{WATCHLIST}_kept_named"), (False, f"{WATCHLIST}_removed_named")],
    )
    def test_a_film_the_turn_showed_is_named_by_its_title(self, keep: bool, key: str) -> None:
        """And by the FILM's title, never the task sharing its number."""
        with publishing_label_items(SHOWN):
            label = build_effect_label("update_watchlist_tool", {"tmdb_id": 27205, "keep": keep})
        assert label == {"i18n_key": key, "values": {"target": "Inception"}}

    @pytest.mark.parametrize("keep", ["true", 1, 0, None, "absent"])
    def test_a_call_that_does_not_say_the_way_is_never_guessed(self, keep: object) -> None:
        """Only a real boolean says the way: ``1`` or ``"true"`` is not read as « kept »."""
        arguments: dict[str, Any] = {"tmdb_id": 27205}
        if keep != "absent":
            arguments["keep"] = keep

        assert build_effect_label("update_watchlist_tool", arguments) == {
            "i18n_key": WATCHLIST,
            "values": {},
        }
        with publishing_label_items(SHOWN):
            named = build_effect_label("update_watchlist_tool", arguments)
        assert named == {"i18n_key": f"{WATCHLIST}_named", "values": {"target": "Inception"}}

    def test_another_film_than_the_one_shown_is_not_named(self) -> None:
        with publishing_label_items(SHOWN):
            label = build_effect_label("update_watchlist_tool", {"tmdb_id": 603, "keep": True})
        assert label == {"i18n_key": f"{WATCHLIST}_kept", "values": {}}

    def test_a_film_kept_from_the_tv_guide_is_named_by_the_film_it_airs(self) -> None:
        """The guide's card carries the film inside the broadcast, under its own title."""
        guide: dict[str, Any] = {
            "broadcast_tf1": {
                "id": "broadcast_tf1",
                "payload": {
                    "id": "broadcast_tf1_2026-11-29T20:10:00+00:00",
                    "title": "Le film du dimanche soir",
                    "film": {"tmdb_id": 27205, "title": "Inception", "year": 2010},
                },
                "meta": {"domain": "broadcasts"},
            }
        }
        with publishing_label_items(guide):
            label = build_effect_label("update_watchlist_tool", {"tmdb_id": 27205, "keep": True})
        assert label == {"i18n_key": f"{WATCHLIST}_kept_named", "values": {"target": "Inception"}}


class TestTheReadStateSaysWhichWay:
    """The same door serves the act that already carried its way (ADR-369)."""

    @pytest.mark.parametrize(
        ("read", "key"), [(True, f"{READ_STATE}_read"), (False, f"{READ_STATE}_unread")]
    )
    def test_the_wording_follows_the_argument(self, read: bool, key: str) -> None:
        label = build_effect_label(
            "set_email_read_state_tool", {"message_ids": ["a", "b"], "read": read}
        )
        assert label == {"i18n_key": key, "values": {"count": 2}}

    def test_without_the_argument_the_older_wording_stays(self) -> None:
        """What every row written before this change carries, and still reads."""
        label = build_effect_label("set_email_read_state_tool", {"message_ids": ["a"]})
        assert label == {"i18n_key": READ_STATE, "values": {"count": 1}}


def _way_keys() -> list[tuple[str, bool]]:
    """Every key a two-way act can carry beyond its own, and whether it names a target."""
    keys: list[tuple[str, bool]] = []
    for tool_name, two_way in sorted(_WAY_VARIANTS.items()):
        for way in two_way.ways:
            keys.append((f"effects.labels.{tool_name}_{way}", False))
            if tool_name in _NAMED_VARIANTS:
                keys.append((f"effects.labels.{tool_name}_{way}_named", True))
    return keys


class TestEveryWayHasItsWording:
    def test_a_variant_belongs_to_a_capability_that_has_a_builder(self) -> None:
        """A variant of a capability nobody declares would never be reached."""
        assert set(_WAY_VARIANTS) <= set(EFFECT_LABEL_BUILDERS)
        assert set(_NAMED_VARIANTS) <= set(EFFECT_LABEL_BUILDERS)

    def test_the_two_ways_of_an_act_differ(self) -> None:
        for tool_name, two_way in _WAY_VARIANTS.items():
            assert len(set(two_way.ways)) == 2, tool_name

    @pytest.mark.parametrize(("key", "named"), _way_keys())
    def test_the_wording_exists_in_all_six_languages(self, key: str, named: bool) -> None:
        for language, table in EFFECT_LABELS.items():
            wording = table.get(key, "")
            assert wording, (language, key)
            assert ("{target}" in wording) is named, (language, key, wording)

    @pytest.mark.parametrize("language", sorted(EFFECT_LABELS))
    def test_a_way_wording_keeps_the_placeholders_of_the_neutral_one(self, language: str) -> None:
        """Same builder, same values: a wording asking for another one renders a hole."""
        table = EFFECT_LABELS[language]
        for tool_name, two_way in _WAY_VARIANTS.items():
            for suffix in ("", "_named") if tool_name in _NAMED_VARIANTS else ("",):
                neutral = set(
                    re.findall(r"\{(\w+)\}", table[f"effects.labels.{tool_name}{suffix}"])
                )
                for way in two_way.ways:
                    wording = table[f"effects.labels.{tool_name}_{way}{suffix}"]
                    assert set(re.findall(r"\{(\w+)\}", wording)) == neutral, (language, wording)

    @pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
    def test_a_kept_film_reads_in_every_language(self, language: str) -> None:
        rendered = render_effect_label(
            {"i18n_key": f"{WATCHLIST}_kept_named", "values": {"target": "Inception"}}, language
        )
        assert "Inception" in rendered
        assert "{" not in rendered, "an unsubstituted placeholder survived"
        removed = render_effect_label(
            {"i18n_key": f"{WATCHLIST}_removed_named", "values": {"target": "Inception"}}, language
        )
        assert removed != rendered, "the two ways read the same"
