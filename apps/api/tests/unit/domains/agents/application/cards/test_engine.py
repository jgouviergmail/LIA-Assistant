"""The one engine that reads a declared view against an approved change.

Every case runs on a small payload shaped like the real ones (a thing created,
changed, removed, an act launched) and asserts what a person would READ — the
rows, never the internals — and what the engine reports as owed to them.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from src.domains.agents.application.cards.engine import owed_row, read_card
from src.domains.agents.application.cards.model import (
    CardContext,
    CardReading,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    Source,
    View,
    said_for_a_series,
    said_when_false,
    said_when_it_is,
    said_when_named,
    said_when_nothing,
    said_when_positive,
)
from src.domains.agents.drafts.card_spec import Block, Note, Row

pytestmark = pytest.mark.unit

LABELS = {
    "name": "Nom",
    "text": "Texte",
    "state": "État",
    "when": "Quand",
    "repeat": "Répétition",
    "level": "Niveau",
    "may_cost": "Peut consommer des jetons",
    "whole_series": "Toute la série est concernée",
    "card.word.nothing": "rien",
    "card.other_change": "Autre changement",
    "card.choice.level.low": "basse",
    "card.choice.level.high": "haute",
    "application_field_voice_mode_enabled": "Saisie vocale",
    "application_field_color_theme": "Couleur",
}
CONTEXT = CardContext(
    labels=LABELS,
    format_dt=lambda raw: f"<{raw}>" if raw else "",
    language="fr",
    timezone="America/New_York",
)

WEEKLY = {
    "freq": "weekly",
    "anchor_date": "2099-01-05",
    "byweekday": [1],
    "times": {"mode": "at", "at": [{"hour": 19, "minute": 0}]},
}
ONCE = {
    "freq": "once",
    "anchor_date": "2099-01-05",
    "times": {"mode": "at", "at": [{"hour": 19, "minute": 0}]},
}


def _view(nature: Nature, *facts: Fact, hidden: dict[str, str] | None = None) -> View:
    return View(nature=nature, family="test", facts=facts, hidden=hidden or {})


def _rows(
    view: View, before: Mapping[str, object], after: Mapping[str, object]
) -> list[tuple[str, str]]:
    reading = read_card(view, before, after, CONTEXT)
    return [(line.label, str(line.value)) for line in reading.lines if isinstance(line, Row)]


def _one_per_line(value: object, _context: CardContext) -> str:
    """A domain's words for a list of parts: one part per line."""
    assert isinstance(value, list)
    return "\n".join(str(part) for part in value)


class TestWhichSideIsRead:
    def test_a_creation_shows_the_thing_it_creates(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.name", "name"))
        assert _rows(view, {"thing": None}, {"thing": {"name": "Ada"}}) == [("Nom", "Ada")]

    def test_a_deletion_shows_the_thing_that_goes(self) -> None:
        view = _view(Nature.DELETE, Fact("thing.name", "name"))
        assert _rows(view, {"thing": {"name": "Ada"}}, {"thing": None}) == [("Nom", "Ada")]

    def test_a_launched_act_reads_its_target_even_when_nothing_stood_before(self) -> None:
        view = _view(Nature.RUN, Fact("export.name", "name"))
        assert _rows(view, {"export": None}, {"export": {"name": "Ada"}}) == [("Nom", "Ada")]

    def test_a_fact_read_in_the_command_says_the_persons_own_words(self) -> None:
        """What a launched act was asked with lives in the command, not in a change."""
        view = _view(
            Nature.RUN,
            Fact("thing.name", "name"),
            Fact("request.comment", "text", source=Source.COMMAND),
        )
        sides = ({"thing": {"name": "Ada"}}, {"thing": {"name": "Ada", "requested": True}})
        asked = read_card(view, *sides, CONTEXT, command={"request": {"comment": "Not true"}})
        silent = read_card(view, *sides, CONTEXT, command={"request": {}})
        assert [(line.label, line.value) for line in asked.lines if isinstance(line, Row)] == [
            ("Nom", "Ada"),
            ("Texte", "Not true"),
        ]
        assert [line.label for line in silent.lines if isinstance(line, Row)] == ["Nom"]

    def test_a_value_nobody_has_is_no_row(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.name", "name"), Fact("thing.text", "text"))
        after = {"thing": {"name": "Ada", "text": None}}
        assert _rows(view, {"thing": None}, after) == [("Nom", "Ada")]


class TestAChange:
    def test_a_changed_value_reads_old_then_new(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.name", "name"))
        rows = _rows(view, {"thing": {"name": "Ada"}}, {"thing": {"name": "Grace"}})
        assert rows == [("Nom", "Ada → Grace")]

    def test_an_unchanged_value_is_shown_once(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.name", "name"), Fact("thing.text", "text"))
        before = {"thing": {"name": "Ada", "text": "a"}}
        after = {"thing": {"name": "Ada", "text": "b"}}
        assert _rows(view, before, after) == [("Nom", "Ada"), ("Texte", "a → b")]

    def test_a_fact_shown_only_when_changed_stays_silent_otherwise(self) -> None:
        view = _view(
            Nature.UPDATE, Fact("thing.name", "name"), Fact("thing.text", "text", show=Show.CHANGED)
        )
        before = {"thing": {"name": "Ada", "text": "a"}}
        after = {"thing": {"name": "Grace", "text": "a"}}
        assert _rows(view, before, after) == [("Nom", "Ada → Grace")]

    def test_a_value_the_person_asked_for_is_said_even_when_it_does_not_move(self) -> None:
        """Asked « high », kept « low » by the service: silence would read as agreement."""
        level = Fact(
            "thing.level", "level", Kind.CHOICE, Show.CHANGED, choices="level", asked="ask.level"
        )
        view = _view(Nature.UPDATE, Fact("thing.name", "name"), level)
        stands = {"thing": {"name": "Ada", "level": "low"}}

        def rows(command: dict[str, object]) -> list[tuple[str, str]]:
            reading = read_card(view, stands, stands, CONTEXT, command=command)
            return [
                (line.label, str(line.value)) for line in reading.lines if isinstance(line, Row)
            ]

        assert rows({"ask": {"level": "high"}}) == [("Nom", "Ada"), ("Niveau", "basse")]
        assert rows({"ask": {}}) == [("Nom", "Ada")]
        assert rows({}) == [("Nom", "Ada")]

    def test_an_emptied_value_says_nothing_is_left(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.text", "text"))
        rows = _rows(view, {"thing": {"text": "a"}}, {"thing": {"text": None}})
        assert rows == [("Texte", "a → rien")]

    def test_what_one_side_does_not_restate_is_not_a_change(self) -> None:
        """An envelope may list, after, only what moves: a fact it leaves out still stands."""
        view = _view(Nature.UPDATE, Fact("thing.name", "name"), Fact("thing.state", "state"))
        before = {"thing": {"name": "Ada", "state": "asleep"}}
        after = {"thing": {"state": "awake"}}
        assert _rows(view, before, after) == [("Nom", "Ada"), ("État", "asleep → awake")]

    def test_a_long_text_that_changes_is_shown_whole_as_it_will_stand(self) -> None:
        """Two paragraphs either side of an arrow are unreadable: the new text is the card."""
        view = _view(Nature.UPDATE, Fact("thing.text", "text", Kind.BLOCK))
        new = "Première ligne.\n\nSeconde ligne."
        reading = read_card(view, {"thing": {"text": "x" * 200}}, {"thing": {"text": new}}, CONTEXT)
        assert reading.lines == (Block("Texte", new, icon=reading.lines[0].icon),)

    def test_a_card_is_never_empty(self) -> None:
        """Nothing changed and every fact waits for a change: the values are still said."""
        view = _view(Nature.UPDATE, Fact("thing.name", "name", show=Show.CHANGED))
        same = {"thing": {"name": "Ada"}}
        assert _rows(view, same, same) == [("Nom", "Ada")]


class TestValuesInWords:
    def test_a_boolean_reads_as_the_interface_says_yes_and_no(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.on", "state"))
        rows = _rows(view, {"thing": {"on": False}}, {"thing": {"on": True}})
        assert rows == [("État", "Non → Oui")]

    def test_an_instant_that_is_not_text_is_refused(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.at", "when", Kind.MOMENT))
        with pytest.raises(ValueError):
            read_card(view, {"thing": None}, {"thing": {"at": 1735689600}}, CONTEXT)

    def test_a_choice_reads_as_its_vocabulary_says(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.level", "level", Kind.CHOICE, choices="level"))
        rows = _rows(view, {"thing": {"level": "low"}}, {"thing": {"level": "high"}})
        assert rows == [("Niveau", "basse → haute")]

    def test_a_switch_read_as_a_choice_uses_the_vocabularys_own_words(self) -> None:
        """A switch has a meaning of its own (« pinned », « paused »): never « True »."""
        labels = {**LABELS, "card.choice.pin.true": "épinglé", "card.choice.pin.false": "libre"}
        context = CardContext(labels, CONTEXT.format_dt, "fr", CONTEXT.timezone)
        view = _view(Nature.UPDATE, Fact("thing.pinned", "state", Kind.CHOICE, choices="pin"))
        reading = read_card(
            view, {"thing": {"pinned": False}}, {"thing": {"pinned": True}}, context
        )
        assert [str(line.value) for line in reading.lines if isinstance(line, Row)] == [
            "libre → épinglé"
        ]

    def test_a_fact_reads_every_thing_of_a_list_through_the_lists_nested_in_it(self) -> None:
        """A declared fact may never read as nothing where the envelope holds values."""
        view = _view(Nature.CREATE, Fact("groups[*].members[*].name", "name"))
        after = {
            "groups": [
                {"members": [{"name": "Ada"}, {"name": "Grace"}]},
                {"members": [{"name": "Linus"}]},
            ]
        }
        assert _rows(view, {"groups": None}, after) == [("Nom", "Ada, Grace, Linus")]
        assert read_card(view, {"groups": None}, after, CONTEXT).unaccounted == ()

    def test_a_tally_reads_each_kind_with_its_count(self) -> None:
        view = _view(Nature.DELETE, Fact("things.by_level", "level", Kind.TALLY, choices="level"))
        before = {"things": {"by_level": {"low": 2, "high": 40, "odd": 1, "none": 0}}}
        assert _rows(view, before, {"things": None}) == [
            ("Niveau", "basse (2), haute (40), odd (1)")
        ]

    def test_a_list_is_joined_the_way_the_readers_language_enumerates(self) -> None:
        """Chinese enumerates with 、, never with a Latin comma."""
        chinese = CardContext(LABELS, CONTEXT.format_dt, "zh-CN", CONTEXT.timezone)
        names = _view(Nature.CREATE, Fact("thing.names", "name"))
        levels = _view(Nature.DELETE, Fact("things.by_level", "level", Kind.TALLY, choices="level"))
        listed = read_card(names, {"thing": None}, {"thing": {"names": ["甲", "乙"]}}, chinese)
        tallied = read_card(
            levels, {"things": {"by_level": {"odd": 1, "even": 2}}}, {"things": None}, chinese
        )
        assert [line.value for line in listed.lines if isinstance(line, Row)] == ["甲、乙"]
        assert [line.value for line in tallied.lines if isinstance(line, Row)] == [
            "odd (1)、even (2)"
        ]

    def test_a_tally_that_is_not_a_table_of_counts_is_refused(self) -> None:
        view = _view(Nature.DELETE, Fact("things.by_level", "level", Kind.TALLY, choices="level"))
        with pytest.raises(ValueError):
            read_card(view, {"things": {"by_level": {"low": {"n": 2}}}}, {"things": None}, CONTEXT)

    def test_a_value_its_own_domain_words_is_read_by_that_domain(self) -> None:
        """A rule is a sentence its domain already writes: the engine asks it, never dumps it."""

        def rule_words(value: object, context: CardContext) -> str:
            assert isinstance(value, dict) and context.language == "fr"
            return f"{value['metric']} sous {value['threshold']}"

        view = _view(Nature.CREATE, Fact("rule", "state", Kind.OWN, words=rule_words))
        after = {"rule": {"metric": "température", "threshold": 0}}
        assert _rows(view, {"rule": None}, after) == [("État", "température sous 0")]
        assert read_card(view, {"rule": None}, after, CONTEXT).unaccounted == ()

    def test_a_count_of_zero_is_not_worth_a_row(self) -> None:
        view = _view(
            Nature.CREATE, Fact("thing.name", "name"), Fact("thing.weight", "level", Kind.COUNT)
        )
        none = _rows(view, {"thing": None}, {"thing": {"name": "Ada", "weight": 0}})
        some = _rows(view, {"thing": None}, {"thing": {"name": "Ada", "weight": 0.8}})
        assert none == [("Nom", "Ada")]
        assert some == [("Nom", "Ada"), ("Niveau", "0.8")]

    def test_a_count_that_falls_to_zero_is_still_a_change(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.weight", "level", Kind.COUNT))
        rows = _rows(view, {"thing": {"weight": 0.8}}, {"thing": {"weight": 0.0}})
        assert rows == [("Niveau", "0.8 → 0")]

    @pytest.mark.parametrize("wrong", ["many", True, [1], {"n": 1}])
    def test_a_count_that_is_no_number_is_refused(self, wrong: object) -> None:
        view = _view(Nature.CREATE, Fact("thing.weight", "level", Kind.COUNT))
        with pytest.raises(ValueError):
            read_card(view, {"thing": None}, {"thing": {"weight": wrong}}, CONTEXT)

    def test_an_option_is_only_worth_a_row_when_it_is_on(self) -> None:
        """A creation lists the options the person turned on, never every one left off."""
        view = _view(
            Nature.CREATE, Fact("thing.name", "name"), Fact("thing.asks", "state", Kind.OPTION)
        )
        off = _rows(view, {"thing": None}, {"thing": {"name": "Ada", "asks": False}})
        on = _rows(view, {"thing": None}, {"thing": {"name": "Ada", "asks": True}})
        assert off == [("Nom", "Ada")]
        assert on == [("Nom", "Ada"), ("État", "Oui")]

    def test_an_option_that_goes_off_is_still_a_change(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.asks", "state", Kind.OPTION))
        rows = _rows(view, {"thing": {"asks": True}}, {"thing": {"asks": False}})
        assert rows == [("État", "Oui → Non")]

    def test_an_option_that_is_no_switch_is_refused(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.asks", "state", Kind.OPTION))
        with pytest.raises(ValueError):
            read_card(view, {"thing": None}, {"thing": {"asks": "yes"}}, CONTEXT)

    def test_a_choice_the_interface_names_reads_the_interfaces_own_words(self) -> None:
        """One vocabulary, one store: what the interface names is never re-translated."""
        view = _view(Nature.UPDATE, Fact("thing.look", "state", Kind.CHOICE, choices="color_theme"))
        rows = _rows(view, {"thing": {"look": "default"}}, {"thing": {"look": "forest"}})
        assert rows == [("État", "Bleu Professionnel → Sauge")]

    def test_a_tally_reads_the_interfaces_own_words_too(self) -> None:
        view = _view(
            Nature.DELETE, Fact("things.by_look", "state", Kind.TALLY, choices="color_theme")
        )
        before = {"things": {"by_look": {"forest": 3, "default": 1}}}
        assert _rows(view, before, {"things": None}) == [
            ("État", "Sauge (3), Bleu Professionnel (1)")
        ]

    def test_a_choice_nobody_named_keeps_its_own_spelling(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.level", "level", Kind.CHOICE, choices="level"))
        assert _rows(view, {"thing": None}, {"thing": {"level": "odd"}}) == [("Niveau", "odd")]

    def test_an_instant_goes_through_the_readers_own_formatter(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.at", "when", Kind.MOMENT))
        after = {"thing": {"at": "2099-01-05T18:00:00+00:00"}}
        assert _rows(view, {"thing": None}, after) == [("Quand", "<2099-01-05T18:00:00+00:00>")]

    def test_a_recurrence_is_said_in_words(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.rule", "repeat", Kind.RECURRENCE))
        rows = _rows(view, {"thing": None}, {"thing": {"rule": WEEKLY}})
        assert rows == [("Répétition", "Toutes les semaines, le lundi, à 19:00")]

    def test_a_wall_time_kept_in_another_zone_names_that_zone(self) -> None:
        """« À 19:00 » is a wall time: read from New York, the thing's own zone is owed."""
        view = _view(
            Nature.CREATE, Fact("thing.rule", "repeat", Kind.RECURRENCE, zone="thing.zone")
        )
        after = {"thing": {"rule": WEEKLY, "zone": "Europe/Paris"}}
        reading = read_card(view, {"thing": None}, after, CONTEXT)
        assert [str(line.value) for line in reading.lines if isinstance(line, Row)] == [
            "Toutes les semaines, le lundi, à 19:00 (Europe/Paris)"
        ]
        assert reading.unaccounted == ()

    def test_a_wall_time_in_the_readers_own_zone_names_none(self) -> None:
        view = _view(
            Nature.CREATE, Fact("thing.rule", "repeat", Kind.RECURRENCE, zone="thing.zone")
        )
        after = {"thing": {"rule": WEEKLY, "zone": "America/New_York"}}
        rows = _rows(view, {"thing": None}, after)
        assert rows == [("Répétition", "Toutes les semaines, le lundi, à 19:00")]

    def test_a_single_occurrence_adds_nothing_to_its_date(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.rule", "repeat", Kind.RECURRENCE))
        assert _rows(view, {"thing": None}, {"thing": {"rule": ONCE}}) == []

    def test_a_series_that_stops_says_so(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.rule", "repeat", Kind.RECURRENCE))
        rows = _rows(view, {"thing": {"rule": WEEKLY}}, {"thing": {"rule": ONCE}})
        assert rows == [("Répétition", "Toutes les semaines, le lundi, à 19:00 → rien")]

    def test_a_long_text_is_a_block_that_keeps_its_paragraphs(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.text", "text", Kind.BLOCK))
        reading = read_card(view, {"thing": None}, {"thing": {"text": "a\n\nb"}}, CONTEXT)
        assert reading.lines == (Block("Texte", "a\n\nb", icon=reading.lines[0].icon),)

    def test_a_text_of_one_line_reads_as_a_row(self) -> None:
        """Only a text that carries its own paragraphs leaves the rows (the classic cards' rule)."""
        view = _view(Nature.CREATE, Fact("thing.text", "text", Kind.BLOCK))
        reading = read_card(view, {"thing": None}, {"thing": {"text": "a"}}, CONTEXT)
        assert reading.lines == (Row("Texte", "a", icon=reading.lines[0].icon),)

    def test_a_changed_text_is_a_row_that_reads_old_then_new(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.text", "text", Kind.BLOCK))
        rows = _rows(view, {"thing": {"text": "a"}}, {"thing": {"text": "b"}})
        assert rows == [("Texte", "a → b")]

    def test_prose_reads_without_its_marks(self) -> None:
        """An answer written in Markdown reads as its words: the marks are not the answer."""
        view = _view(Nature.CREATE, Fact("thing.text", "text", Kind.PROSE))
        reading = read_card(view, {"thing": None}, {"thing": {"text": "**Réservé**"}}, CONTEXT)
        assert reading.lines == (Row("Texte", "Réservé", icon=reading.lines[0].icon),)

    def test_prose_keeps_its_paragraphs_in_a_block(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.text", "text", Kind.PROSE))
        text = "Salle *réservée*.\n\n- jeudi\n- [plan](https://example.test/plan)"
        reading = read_card(view, {"thing": None}, {"thing": {"text": text}}, CONTEXT)
        # The flattening door's own forms: a bullet, a link with its address.
        flattened = "Salle réservée.\n\n• jeudi\n• plan (https://example.test/plan)"
        assert reading.lines == (Block("Texte", flattened, icon=reading.lines[0].icon),)

    def test_a_domain_s_words_that_carry_paragraphs_leave_the_rows(self) -> None:
        """Sections a domain puts into words, one per line, read as a block."""
        view = _view(
            Nature.CREATE,
            Fact("thing.parts", "text", Kind.OWN, words=_one_per_line),
        )
        reading = read_card(view, {"thing": None}, {"thing": {"parts": ["a", "b"]}}, CONTEXT)
        assert reading.lines == (Block("Texte", "a\nb", icon=reading.lines[0].icon),)

    def test_a_domain_s_changed_paragraphs_show_the_new_text_whole(self) -> None:
        view = _view(
            Nature.UPDATE,
            Fact("thing.parts", "text", Kind.OWN, words=_one_per_line),
        )
        reading = read_card(
            view, {"thing": {"parts": ["a"]}}, {"thing": {"parts": ["a", "b"]}}, CONTEXT
        )
        assert reading.lines == (Block("Texte", "a\nb", icon=reading.lines[0].icon),)

    def test_an_absent_value_reads_as_what_it_stands_for(self) -> None:
        """A setting never chosen is no « nothing »: it follows something, which is said."""
        view = _view(
            Nature.UPDATE,
            Fact(
                "thing.how",
                "state",
                Kind.OWN,
                words=lambda value, _context: f"<{value}>",
                nothing="inherited",
            ),
        )
        rows = _rows(view, {"thing": {"how": None}}, {"thing": {"how": "always"}})
        assert rows == [("État", "<inherited> → <always>")]

    def test_an_absent_value_with_no_stand_in_says_nothing(self) -> None:
        view = _view(
            Nature.UPDATE,
            Fact("thing.how", "state", Kind.OWN, words=lambda value, _context: f"<{value}>"),
        )
        rows = _rows(view, {"thing": {"how": None}}, {"thing": {"how": "always"}})
        assert rows == [("État", "rien → <always>")]

    def test_prose_that_is_not_text_is_refused(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.text", "text", Kind.PROSE))
        with pytest.raises(ValueError):
            read_card(view, {"thing": None}, {"thing": {"text": {"md": "x"}}}, CONTEXT)

    def test_a_structure_with_no_declared_reading_is_refused(self) -> None:
        """Never a dump: a value nobody said how to read stops the card."""
        view = _view(Nature.CREATE, Fact("thing.rule", "repeat"))
        with pytest.raises(ValueError):
            read_card(view, {"thing": None}, {"thing": {"rule": WEEKLY}}, CONTEXT)


def _said_after(
    consequence: Consequence, before: dict[str, object], after: dict[str, object]
) -> list[str]:
    """What a view of one name and that consequence warns of, beside its row."""
    view = View(
        nature=Nature.UPDATE,
        family="test",
        facts=(Fact("name", "name"),),
        consequences=(consequence,),
    )
    reading = read_card(view, {"name": "Ada", **before}, {"name": "Ada", **after}, CONTEXT)
    assert reading.lines == (Row("Nom", "Ada", icon=reading.lines[0].icon),), "facts stay facts"
    return _warned(reading)


def _warned(reading: CardReading) -> list[str]:
    assert all(isinstance(line, Note) for line in reading.consequences)
    return [line.text for line in reading.consequences if isinstance(line, Note)]


class TestConsequences:
    """One short sentence, said only when the change has the effect it names."""

    def test_the_effect_of_a_switch_is_said_when_it_is_on(self) -> None:
        costs = Consequence("may_cost", "costs")
        assert _said_after(costs, {"costs": False}, {"costs": True}) == [
            "Peut consommer des jetons"
        ]
        assert _said_after(costs, {"costs": True}, {"costs": False}) == []

    def test_the_effect_of_switching_off_is_said_when_it_goes_off(self) -> None:
        erased = Consequence("may_cost", "keep", said_when_false)
        assert _said_after(erased, {"keep": True}, {"keep": False}) == ["Peut consommer des jetons"]
        assert _said_after(erased, {"keep": False}, {"keep": True}) == []
        assert _said_after(erased, {}, {}) == []

    def test_the_effect_of_naming_a_setting_is_said_whatever_its_value(self) -> None:
        named = Consequence("may_cost", "budget", said_when_named)
        assert _said_after(named, {"budget": 1}, {"budget": 0}) == ["Peut consommer des jetons"]
        assert _said_after(named, {}, {}) == []

    def test_the_effect_on_a_series_is_never_said_of_a_single_occurrence(self) -> None:
        whole = Consequence("whole_series", "thing.rule", said_for_a_series)
        view = View(Nature.DELETE, "test", (Fact("thing.name", "name"),), consequences=(whole,))
        series = read_card(
            view, {"thing": {"name": "Ada", "rule": WEEKLY}}, {"thing": None}, CONTEXT
        )
        single = read_card(view, {"thing": {"name": "Ada", "rule": ONCE}}, {"thing": None}, CONTEXT)
        assert _warned(series) == ["Toute la série est concernée"]
        assert _warned(single) == []

    def test_an_effect_the_operation_always_has_is_always_said(self) -> None:
        assert _said_after(Consequence("may_cost"), {}, {}) == ["Peut consommer des jetons"]

    def test_the_effect_of_a_removal_is_decided_by_what_stood(self) -> None:
        """After a removal nothing stands: the consequence reads the thing that goes."""
        costs = Consequence("may_cost", "thing.costs")
        view = View(Nature.DELETE, "test", (Fact("thing.name", "name"),), consequences=(costs,))
        reading = read_card(
            view, {"thing": {"name": "Ada", "costs": True}}, {"thing": None}, CONTEXT
        )
        assert _warned(reading) == ["Peut consommer des jetons"]

    def test_an_effect_tied_to_one_value_is_said_for_that_value_alone(self) -> None:
        lifted = Consequence("may_cost", "thing.state", said_when_it_is("blocked"))
        view = View(Nature.DELETE, "test", (Fact("thing.name", "name"),), consequences=(lifted,))

        def warned(thing: dict[str, object]) -> list[str]:
            return _warned(read_card(view, {"thing": thing}, {"thing": None}, CONTEXT))

        assert warned({"name": "Ada", "state": "blocked"}) == ["Peut consommer des jetons"]
        assert warned({"name": "Ada", "state": "active"}) == []
        assert warned({"name": "Ada"}) == []

    def test_an_effect_tied_to_a_count_is_said_when_there_is_something_to_count(self) -> None:
        some = Consequence("may_cost", "blocked", said_when_positive)
        assert _said_after(some, {"blocked": 0}, {"blocked": 2}) == ["Peut consommer des jetons"]
        assert _said_after(some, {"blocked": 2}, {"blocked": 0}) == []
        assert _said_after(some, {"blocked": False}, {"blocked": True}) == []
        assert _said_after(some, {}, {}) == []

    def test_an_effect_tied_to_an_absence_is_said_when_the_envelope_names_nothing(self) -> None:
        """A scope with no single target (« every entry ») names its target to say there is none."""
        whole = Consequence("whole_series", "scope.entry", said_when_nothing)
        view = View(Nature.DELETE, "test", (Fact("scope.count", "name"),), consequences=(whole,))

        def warned(scope: dict[str, object]) -> list[str]:
            return _warned(read_card(view, {"scope": scope}, {"scope": None}, CONTEXT))

        assert warned({"count": 3, "entry": None}) == ["Toute la série est concernée"]
        assert warned({"count": 1, "entry": {"title": "Ada"}}) == []
        assert warned({"count": 3}) == []

    def test_an_effect_of_a_change_is_never_said_of_a_value_asked_as_it_stands(self) -> None:
        """A service that acts on a CHANGE does nothing for a value set to what it was."""
        changed = Consequence("may_cost", "budget", said_when_named, changed_only=True)
        assert _said_after(changed, {"budget": 1}, {"budget": 2}) == ["Peut consommer des jetons"]
        assert _said_after(changed, {"budget": 2}, {"budget": 2}) == []
        assert _said_after(changed, {}, {}) == []

    def test_the_same_effect_is_said_once(self) -> None:
        view = View(
            nature=Nature.UPDATE,
            family="test",
            facts=(Fact("name", "name"),),
            consequences=(
                Consequence("may_cost", "a", said_when_named),
                Consequence("may_cost", "b", said_when_named),
            ),
        )
        reading = read_card(
            view, {"name": "Ada", "a": 1, "b": 1}, {"name": "Ada", "a": 2, "b": 2}, CONTEXT
        )
        assert _warned(reading) == ["Peut consommer des jetons"]
        assert reading.unaccounted == ("a", "b")


class TestWhatIsOwedToThePerson:
    def test_a_change_nobody_declared_is_reported(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.name", "name"))
        before = {"thing": {"name": "Ada", "limit": 3}}
        after = {"thing": {"name": "Ada", "limit": 9}}
        assert read_card(view, before, after, CONTEXT).unaccounted == ("thing.limit",)

    def test_identifiers_proofs_and_the_act_itself_are_never_owed(self) -> None:
        view = _view(Nature.RUN, Fact("thing.name", "name"))
        before = {"thing": {"name": "Ada", "id": "a", "state_digest": "x", "send_requested": False}}
        after = {"thing": {"name": "Ada", "id": "b", "state_digest": "y", "send_requested": True}}
        assert read_card(view, before, after, CONTEXT).unaccounted == ()

    def test_a_change_nobody_declared_is_shown_raw_never_dropped(self) -> None:
        """The safety net of an incomplete declaration: ugly, whole, and under its own label."""
        before = {"thing": {"limit": 3}}
        after = {"thing": {"limit": {"max": 9}}}
        row = owed_row("thing.limit", before, after, CONTEXT)
        assert (row.label, row.value) == ("Autre changement", 'limit = 3 → {"max": 9}')

    def test_a_reference_that_moves_is_owed_like_any_value(self) -> None:
        """Only a thing's OWN id names nothing: a reference that changes is a move."""
        view = _view(Nature.UPDATE, Fact("thing.name", "name"))
        before = {"thing": {"name": "Ada", "space_id": "a"}}
        after = {"thing": {"name": "Ada", "space_id": "b"}}
        assert read_card(view, before, after, CONTEXT).unaccounted == ("thing.space_id",)

    def test_a_value_that_appears_or_goes_reads_from_or_to_nothing(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.name", "name"), Fact("thing.extra.text", "text"))
        appears = _rows(
            view,
            {"thing": {"name": "Ada", "extra": None}},
            {"thing": {"name": "Ada", "extra": {"text": "a"}}},
        )
        goes = _rows(
            view,
            {"thing": {"name": "Ada", "extra": {"text": "a"}}},
            {"thing": {"name": "Ada", "extra": None}},
        )
        assert appears == [("Nom", "Ada"), ("Texte", "rien → a")]
        assert goes == [("Nom", "Ada"), ("Texte", "a → rien")]

    def test_what_the_after_side_does_not_restate_stands_and_is_not_owed(self) -> None:
        """An envelope may list, after, only what the operation sets: the rest is kept."""
        view = _view(Nature.UPDATE, Fact("thing.state", "state"))
        before = {"thing": {"name": "Ada", "state": "asleep", "limit": 3}}
        after = {"thing": {"state": "awake"}}
        assert read_card(view, before, after, CONTEXT).unaccounted == ()

    def test_a_value_only_the_after_side_holds_is_owed(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.state", "state"))
        before = {"thing": {"state": "asleep"}}
        after = {"thing": {"state": "awake", "restarts_at": 1}}
        assert read_card(view, before, after, CONTEXT).unaccounted == ("thing.restarts_at",)

    def test_a_structure_an_update_clears_is_owed_field_by_field(self) -> None:
        """Clearing is said by an explicit nothing — never by leaving the thing out."""
        view = _view(Nature.UPDATE, Fact("thing.name", "name"))
        before = {"thing": {"name": "Ada"}, "extra": {"note": "x"}}
        after = {"thing": {"name": "Ada"}, "extra": None}
        assert read_card(view, before, after, CONTEXT).unaccounted == ("extra.note",)

    def test_a_fact_worded_from_several_leaves_accounts_for_those_and_no_other(self) -> None:
        """A sentence made of three values covers those three: a fourth is still owed."""

        def rule_words(value: object, context: CardContext) -> str:
            assert isinstance(value, dict)
            return f"{value['metric']} sous {value['threshold']}"

        rule = Fact("rule", "state", Kind.OWN, words=rule_words, reads=("metric", "threshold"))
        view = _view(Nature.UPDATE, rule)
        before = {"rule": {"metric": "gel", "threshold": 0, "place": "home"}}
        after = {"rule": {"metric": "gel", "threshold": -3, "place": "all"}}
        reading = read_card(view, before, after, CONTEXT)
        assert [(line.label, line.value) for line in reading.lines if isinstance(line, Row)] == [
            ("État", "gel sous 0 → gel sous -3")
        ]
        assert reading.unaccounted == ("rule.place",)

    def test_a_path_declared_hidden_is_not_owed(self) -> None:
        view = _view(
            Nature.UPDATE,
            Fact("thing.name", "name"),
            hidden={"thing.counter": "derived from the name"},
        )
        before = {"thing": {"name": "Ada", "counter": {"n": 1}}}
        after = {"thing": {"name": "Grace", "counter": {"n": 2}}}
        assert read_card(view, before, after, CONTEXT).unaccounted == ()

    def test_a_deletion_owes_nothing_beyond_naming_what_goes(self) -> None:
        view = _view(Nature.DELETE, Fact("thing.name", "name"))
        before = {"thing": {"name": "Ada", "limit": 3}}
        assert read_card(view, before, {"thing": None}, CONTEXT).unaccounted == ()

    def test_a_creation_owes_every_value_of_what_it_creates(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.name", "name"))
        after = {"thing": {"name": "Ada", "limit": 3, "note": None}}
        assert read_card(view, {"thing": None}, after, CONTEXT).unaccounted == ("thing.limit",)

    def test_two_ways_of_holding_nothing_are_no_change(self) -> None:
        view = _view(Nature.UPDATE, Fact("thing.name", "name"))
        before = {"thing": {"name": "Ada", "tags": None}}
        after = {"thing": {"name": "Ada", "tags": []}}
        assert read_card(view, before, after, CONTEXT).unaccounted == ()

    def test_a_list_of_things_is_owed_field_by_field(self) -> None:
        view = _view(Nature.CREATE, Fact("thing.name", "name"))
        after = {"thing": {"name": "Ada", "parts": [{"label": "a", "id": "1"}]}}
        reading = read_card(view, {"thing": None}, after, CONTEXT)
        assert reading.unaccounted == ("thing.parts[*].label",)


class TestFlatSettings:
    def test_each_setting_is_one_row_under_its_own_label(self) -> None:
        view = View(nature=Nature.UPDATE, family="test", flat=True)
        rows = _rows(view, {"voice_mode_enabled": False}, {"voice_mode_enabled": True})
        assert rows == [("Saisie vocale", "Non → Oui")]

    def test_a_setting_asked_as_it_already_stands_is_still_said(self) -> None:
        view = View(nature=Nature.UPDATE, family="test", flat=True)
        rows = _rows(view, {"voice_mode_enabled": True}, {"voice_mode_enabled": True})
        assert rows == [("Saisie vocale", "Oui")]

    def test_a_setting_reads_the_choice_the_interface_shows(self) -> None:
        view = View(nature=Nature.UPDATE, family="test", flat=True, interface_choices=True)
        rows = _rows(view, {"color_theme": "default"}, {"color_theme": "forest"})
        assert rows == [("Couleur", "Bleu Professionnel → Sauge")]

    def test_a_homonymous_field_of_another_family_keeps_its_own_values(self) -> None:
        """Equal field names do not imply equal domains: the interface's words are opt-in."""
        view = View(nature=Nature.UPDATE, family="test", flat=True)
        rows = _rows(view, {"color_theme": "default"}, {"color_theme": "forest"})
        assert rows == [("Couleur", "default → forest")]

    def test_a_setting_nobody_labelled_is_refused(self) -> None:
        view = View(nature=Nature.UPDATE, family="test", flat=True)
        with pytest.raises(KeyError):
            read_card(view, {"unknown_setting": 1}, {"unknown_setting": 2}, CONTEXT)

    def test_a_setting_the_view_declares_reads_its_own_way_the_others_by_kind(self) -> None:
        """A time of day kept as minutes reads as one; every other setting keeps its row."""
        minutes = Fact(
            "voice_mode_enabled",
            "application_field_voice_mode_enabled",
            Kind.OWN,
            words=lambda value, _context: f"{value} min",
        )
        view = View(nature=Nature.UPDATE, family="test", flat=True, facts=(minutes,))
        before = {"voice_mode_enabled": 420, "color_theme": "default"}
        after = {"voice_mode_enabled": 480, "color_theme": "forest"}
        assert _rows(view, before, after) == [
            ("Saisie vocale", "420 min → 480 min"),
            ("Couleur", "default → forest"),
        ]
