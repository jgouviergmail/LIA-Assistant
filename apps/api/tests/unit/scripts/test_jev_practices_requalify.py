"""A requalification reads what a model version would decide — and what a call can hide.

Every gate is read again when the provider ships another version (ADR-325 amendment
2026-12-18). Two readings of that day were wrong before they were right, and are held
here: rows asked of two versions must not answer for one another, and a call that applied
nothing can hold an answer standing on the wrong side of its gate.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from scripts.jev_practices import requalify
from scripts.jev_practices.requalify import (
    hidden_answers,
    parse_at,
    plan,
    rows_for,
    summarize,
    sweep,
    unaccounted_usages,
)
from scripts.jev_practices.requalify_readings import PROPERTIES, Bench, Source, benches
from src.domains.llm_config.jev_gates import gate
from src.domains.llm_config.jev_registry import JevUsage

pytestmark = pytest.mark.unit

OLD, NEW = "jev-old", "jev-new"
RADIO = JevUsage.RADIO_VERIFICATION


def _bench(name: str) -> Bench:
    return next(bench for bench in benches() if bench.name == name)


def _row(model: str, variant: str, split: str, case: str, draw: int, **more: Any) -> dict[str, Any]:
    return {"model": model, "variant": variant, "split": split, "case": case, "draw": draw, **more}


def _script(case: str, lines: dict[str, float], unsupported: list[str]) -> dict[str, Any]:
    """One radio script as the harness keeps it: a Noul a line, the lines to flag as gold."""
    return _row(
        NEW,
        "current",
        "calibration",
        case,
        0,
        gold={"unsupported": unsupported},
        answers={name: {"type": "noul", "noul": value} for name, value in lines.items()},
    )


def _at(margin: str) -> dict[str, dict[str, Decimal]]:
    return {RADIO.value: {"line_margin": Decimal(margin)}}


class TestRowsOfOneVersion:
    def test_a_split_asked_for_the_comparison_is_read_from_that_pass_alone(self) -> None:
        rows = [
            _row(NEW, "current", "calibration", "c1", 0, tag="deployment"),
            _row(NEW, f"current@{NEW}", "calibration", "c1", 0, tag="comparison"),
            _row(NEW, "current", "holdout", "h1", 0, tag="deployment"),
        ]

        kept = {(row["split"], row["tag"]) for row in rows_for(rows, NEW, Source("demo"))}

        # The compared split comes from its pass; a split with none keeps the model's own.
        assert kept == {("calibration", "comparison"), ("holdout", "deployment")}

    def test_another_versions_rows_and_another_variants_never_answer(self) -> None:
        rows = [
            _row(OLD, "current", "calibration", "c1", 0),
            _row(NEW, "candidate", "calibration", "c1", 0),
            _row(NEW, f"current@{OLD}", "calibration", "c1", 0),
        ]

        assert rows_for(rows, NEW, Source("demo")) == []

    def test_a_case_identifier_is_unique_within_its_split_only(self) -> None:
        rows = [
            _row(NEW, "current", "fresh2", "second00", 0),
            _row(NEW, "current", "fresh5", "second00", 0),
            _row(NEW, "current", "fresh5", "second00", 0, tag="asked again"),
        ]

        kept = rows_for(rows, NEW, Source("demo"))

        assert sorted(row["split"] for row in kept) == ["fresh2", "fresh5"]
        assert [row.get("tag") for row in kept if row["split"] == "fresh5"] == ["asked again"]

    def test_a_source_may_read_some_splits_only(self) -> None:
        rows = [
            _row(NEW, "current", "shapes", "s1", 0),
            _row(NEW, "current", "calibration", "c1", 0),
        ]

        kept = rows_for(rows, NEW, Source("demo", splits=frozenset({"shapes"})))

        assert [row["case"] for row in kept] == ["s1"]


class TestAnAnswerHiddenBehindItsNeighbour:
    """The radio's first reading of 2026-12-18: no script verified wrongly, one line was."""

    def test_a_script_handed_back_still_shows_its_line_on_the_flagged_side(self) -> None:
        bench = _bench("radio_verification")
        # A supported line read 0.87, and its neighbour in doubt: nothing is applied.
        masked = _script("masked", {"line1": 0.87, "line2": 0.60}, unsupported=[])

        applied = bench.read(masked, _at("0.15"))["decision"]
        alone = hidden_answers(bench, [masked], _at("0.15"))

        assert (applied.wrong, applied.right) == (0, 0)
        assert alone is not None
        assert alone["supported_draws_on_the_flagged_side"] == 1
        assert alone["highest_supported_line"] == 0.87
        # No line stands on the wrong side up to this margin: one hundredth under 0.13.
        assert alone["widest_margin_clear_of_every_line"] == 0.12

    def test_the_same_line_without_that_neighbour_is_a_wrong_decision(self) -> None:
        bench = _bench("radio_verification")
        alone_in_doubt = _script("bare", {"line1": 0.87, "line2": 0.99}, unsupported=["line2"])

        at_the_first_reading = bench.read(alone_in_doubt, _at("0.15"))["decision"]
        at_the_declared_level = bench.read(alone_in_doubt, {})["decision"]

        assert at_the_first_reading.wrong == 1
        assert (at_the_declared_level.wrong, at_the_declared_level.right) == (0, 0)

    def test_the_declared_margin_clears_the_line_whatever_its_neighbours(self) -> None:
        bench = _bench("radio_verification")
        masked = _script("masked", {"line1": 0.87, "line2": 0.60}, unsupported=[])

        alone = hidden_answers(bench, [masked], {})

        assert alone is not None
        assert alone["supported_draws_on_the_flagged_side"] == 0
        assert (
            float(gate(RADIO, "line_margin").default) <= alone["widest_margin_clear_of_every_line"]
        )

    def test_an_unsupported_line_read_as_supported_is_counted_too(self) -> None:
        bench = _bench("radio_verification")
        missed = _script("missed", {"line1": 0.05, "line2": 0.50}, unsupported=["line1"])

        alone = hidden_answers(bench, [missed], _at("0.15"))

        assert alone is not None
        assert alone["unsupported_draws_on_the_supported_side"] == 1
        assert alone["lowest_unsupported_line"] == 0.05

    def test_an_item_on_the_wrong_side_of_an_exclusion_list_is_read_alone(self) -> None:
        bench = _bench("hitl_exclusion")
        row = _row(
            NEW,
            "current",
            "holdout",
            "list",
            0,
            gold={"keep": [1], "count": 2},
            answers={
                # Kept where the corpus excludes it, firmly; its neighbour abstains.
                "item_0": _choice("keep", 0.94, ("exclude", "keep", "uncertain")),
                "item_1": _choice("uncertain", 0.90, ("exclude", "keep", "uncertain")),
                "reference_scope": _choice("clear", 1.0, ("clear", "uncertain")),
            },
        )

        applied = bench.read(row, {})["decision"]
        alone = hidden_answers(bench, [row], {})

        assert (applied.wrong, applied.right) == (0, 0)
        assert alone is not None
        assert list(alone["items_on_the_wrong_side"]) == ["holdout:list:item_0"]
        assert alone["of_them_at_the_level"] == 1

    def test_a_usage_whose_answers_decide_alone_has_nothing_to_hide(self) -> None:
        assert hidden_answers(_bench("meeting_template"), [], {}) is None


def _choice(choice: str, probability: float, options: tuple[str, ...]) -> dict[str, Any]:
    rest = round((1 - probability) / (len(options) - 1), 4)
    return {
        "type": "choice",
        "choice": choice,
        "confidence": probability,
        "probabilities": {option: probability if option == choice else rest for option in options},
    }


class TestOneGateMovedAlone:
    def test_the_safe_level_and_the_nearest_wrong_case_are_read_from_the_rows(self) -> None:
        bench = _bench("radio_verification")
        declared = gate(RADIO, "line_margin")
        rows = [
            # Flagged, wrongly, from a margin of 0.25 (it reads 0.75).
            _script("near", {"line1": 0.75}, unsupported=[]),
            # Decided rightly at every margin the gate offers.
            _script("plain", {"line1": 0.01, "line2": 0.99}, unsupported=["line2"]),
        ]

        summary = summarize(declared, sweep(bench, RADIO, declared, rows, {}))["decisions"][
            "decision"
        ]

        assert summary["wrong_at_reference"] == 0
        assert summary["loosest_safe_level"] == 0.24
        assert summary["nearest_wrong"]["case"] == "calibration:near"
        assert summary["nearest_wrong"]["edge"] == 0.25
        # From the declared margin towards the first wrong one.
        assert summary["nearest_wrong"]["distance"] == pytest.approx(0.25 - float(declared.default))

    def test_candidate_levels_name_declared_gates_only(self) -> None:
        assert parse_at("radio_verification.line_margin=0.05") == {
            RADIO.value: {"line_margin": Decimal("0.05")}
        }
        assert parse_at("") == {}
        for unknown in ("radio_verification.nope=0.1", "no_such_usage.path=0.9"):
            with pytest.raises(SystemExit):
                parse_at(unknown)

    def test_a_candidate_level_is_one_the_screen_would_store(self) -> None:
        declared = gate(RADIO, "line_margin")
        name = f"{RADIO.value}.line_margin"
        # Both bounds are levels; one hundredth beyond either, a finer step, a word and a
        # missing value are refused instead of read as something else.
        assert parse_at(f"{name}={declared.minimum},") == {
            RADIO.value: {"line_margin": declared.minimum}
        }
        assert parse_at(f"{name}={declared.maximum}")[RADIO.value]["line_margin"] == (
            declared.maximum
        )
        step = Decimal("0.01")
        for refused in (
            f"{name}={declared.maximum + step}",
            f"{name}={declared.minimum - step}",
            f"{name}={declared.minimum + step / 2}",
            f"{name}=strict",
            f"{name}=NaN",
            name,
        ):
            with pytest.raises(SystemExit):
                parse_at(refused)


class TestThePassOfAVersion:
    def test_it_asks_what_the_report_reads_once_under_its_shipped_variant(self) -> None:
        commands = plan(NEW, 5)

        asked = [
            (command.split("--exp ")[1].split()[0], command.split("--variants ")[1].split()[0])
            for command in commands
        ]
        read = {(source.exp, source.variant) for bench in benches() for source in bench.sources}
        assert len(asked) == len(set(asked))
        # Derived from the report's own sources: a bench cannot be read and not asked.
        assert read <= set(asked)
        assert {("psyche", "current"), ("observers", "current")} <= set(asked)
        assert all(f"--draws 5 --model {NEW}" in command for command in commands)
        # An experiment keeps the candidates it once compared: the shipped one is named.
        assert ("consultation", "shipped") in asked

    def test_an_experiment_repeating_another_ones_corpora_is_asked_its_own_splits(self) -> None:
        commands = plan(NEW, 5)

        [limits] = [command for command in commands if "--exp mode_limits " in command]
        [mode] = [command for command in commands if "--exp execution_mode " in command]
        assert limits.endswith("--variants rank_named --split shapes,fresh3,fresh4,fresh5,e2e")
        assert "--split" not in mode


class TestEveryUsageIsAccountedFor:
    """A version is read on every usage of the registry, or the gap is said with why."""

    _MODULE = "scripts.jev_practices.requalify"

    def test_the_registry_holds_no_usage_the_report_skips_in_silence(self) -> None:
        assert unaccounted_usages() == []

    def test_a_usage_without_a_bench_is_named(self, monkeypatch: pytest.MonkeyPatch) -> None:
        kept = [bench for bench in benches() if bench.name != "meeting_template"]
        monkeypatch.setattr(f"{self._MODULE}.benches", lambda: kept)

        assert unaccounted_usages() == [JevUsage.MEETING_TEMPLATE.value]

    def test_a_usage_that_decides_or_holds_a_gate_is_never_declared_unread(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        kept = [
            bench for bench in benches() if bench.name not in ("radio_verification", "story_repeat")
        ]
        monkeypatch.setattr(f"{self._MODULE}.benches", lambda: kept)
        monkeypatch.setattr(
            f"{self._MODULE}._UNREAD",
            {
                **requalify._UNREAD,
                # It decides.
                JevUsage.RADIO_VERIFICATION: "no corpus",
                # It only observes, but a level of its own is declared.
                JevUsage.STORY_REPEAT: "no corpus",
            },
        )

        assert unaccounted_usages() == sorted(
            [JevUsage.RADIO_VERIFICATION.value, JevUsage.STORY_REPEAT.value]
        )

    def test_a_reading_declared_elsewhere_names_a_bench_or_an_observation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        elsewhere = {**requalify._READ_WITHOUT_A_SWEEP, JevUsage.OBSERVE_MEMORY: "nowhere"}
        monkeypatch.setattr(f"{self._MODULE}._READ_WITHOUT_A_SWEEP", elsewhere)

        assert unaccounted_usages() == [JevUsage.OBSERVE_MEMORY.value]

    def test_a_pass_is_refused_while_a_usage_has_no_reading(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        kept = [bench for bench in benches() if bench.name != "memory_pin"]
        monkeypatch.setattr(f"{self._MODULE}.benches", lambda: kept)
        monkeypatch.setattr("sys.argv", ["requalify", "--models", NEW, "--plan"])

        with pytest.raises(SystemExit, match=JevUsage.MEMORY_PIN.value):
            requalify.main()

    def test_what_nothing_reads_is_said_before_the_paid_commands(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("sys.argv", ["requalify", "--models", NEW, "--plan"])

        requalify.main()

        said = capsys.readouterr().out
        for usage in requalify._UNREAD:
            assert f"not read: {usage.value}" in said
        assert said.index("not read:") < said.index("python -m scripts.jev_practices.run")


class TestWhatAReadingTakesFromItsSource:
    """A list the product already holds is read from it, never written a second time."""

    def test_the_engine_properties_are_the_ones_a_verdict_reads(self) -> None:
        from src.domains.agents.services.analysis import jev_execution_mode

        assert PROPERTIES == tuple(key for key, _prompt, _reason in jev_execution_mode._QUESTIONS)


class TestAReadingIsItsConsumersVerdict:
    """The tool hands each kept answer back to the product: no rule is rewritten for it."""

    def test_an_engine_property_at_the_coin_flip_is_not_absent(self) -> None:
        # Decided at a 0.50 margin, yet leaning yes: the consumer sends the turn to the loop.
        bench = _bench("execution_mode")
        answers = {
            name: {"type": "noul", "noul": 0.0}
            for name in ("computed", "cross_check", "named_in_text")
        }
        gold = {"needs_loop": False, "ambiguous": False}
        flat = _row(NEW, "current", "c", "plain", 0, gold=gold, answers=answers)
        even = {**flat, "answers": {**answers, "open_ended": {"type": "noul", "noul": 0.5}}}
        calm = {**flat, "answers": {**answers, "open_ended": {"type": "noul", "noul": 0.49}}}

        assert bench.read(even, {})["decision"].right == 0
        assert bench.read(calm, {})["decision"].right == 1
        # An answer missing for one property decides nothing.
        assert bench.read(flat, {})["decision"].right == 0

    def test_a_listing_is_served_through_its_two_keys_or_not_at_all(self) -> None:
        bench = _bench("consultation")
        gold = {"bounded": False, "candidates": ["email_recent", "email_unread"]}
        options = ("other", "email_recent", "email_unread")

        def asked(choice: str, steering: float | None) -> dict[str, Any]:
            answers: dict[str, Any] = {"selection": _choice(choice, 1.0, options)}
            if steering is not None:
                answers["steering"] = {"type": "noul", "noul": steering}
            expected = {**gold, "expected": "email_recent"}
            return _row(NEW, "shipped", "c", "listing", 0, gold=expected, answers=answers)

        assert bench.read(asked("email_recent", 0.0), {})["decision"].right == 1
        assert bench.read(asked("email_unread", 0.0), {})["decision"].wrong == 1
        # The request is judged to steer, the second key is absent, or the planner is chosen.
        for refused in (
            asked("email_recent", 0.9),
            asked("email_recent", None),
            asked("other", 0.0),
        ):
            tally = bench.read(refused, {})["decision"]
            assert (tally.wrong, tally.right) == (0, 0)

    def test_a_template_is_selected_through_its_selections_own_gate(self) -> None:
        bench = _bench("meeting_template")
        level = float(gate(JevUsage.MEETING_TEMPLATE, "template").default)
        gold = {
            "keys": {"c0": "builtin:minutes", "c1": "builtin:interview"},
            "expected": ["interview"],
        }

        def asked(choice: str, confidence: float) -> dict[str, Any]:
            # All the mass on one option: the confidence handed on is the provider's own.
            answer = {**_choice(choice, 1.0, ("c0", "c1", "none")), "confidence": confidence}
            answers = {"selection": answer}
            return _row(NEW, "current", "c", "transcript", 0, gold=gold, answers=answers)

        assert bench.read(asked("c1", level), {})["decision"].right == 1
        assert bench.read(asked("c0", level), {})["decision"].wrong == 1
        # Below the gate, an abstention, or a level raised for the reading: no template.
        raised = {JevUsage.MEETING_TEMPLATE.value: {"template": Decimal("0.99")}}
        for refused, levels in (
            (asked("c1", round(level - 0.01, 2)), {}),
            (asked("none", 1.0), {}),
            (asked("c1", level), raised),
        ):
            tally = bench.read(refused, levels)["decision"]
            assert (tally.wrong, tally.right) == (0, 0)

    def test_a_fact_is_pinned_from_the_declared_level_up(self) -> None:
        bench = _bench("memory_pin")
        level = float(gate(JevUsage.MEMORY_PIN, "lasting").default)

        def fact(value: float, lasting: bool) -> dict[str, Any]:
            answers = {"selection": {"type": "noul", "noul": value}}
            return _row(NEW, "current", "c", "fact", 0, gold={"lasting": lasting}, answers=answers)

        assert bench.read(fact(level, True), {})["kept"].right == 1
        assert bench.read(fact(round(level - 0.01, 2), True), {})["kept"].wrong == 1
        assert bench.read(fact(level, False), {})["pinned"].wrong == 1
