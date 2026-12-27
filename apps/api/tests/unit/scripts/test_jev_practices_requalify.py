"""A requalification reads what a model version would decide — and what a call can hide.

Every gate is read again when the provider ships another version (ADR-325 amendment
2026-12-18). Two readings of that day were wrong before they were right, and are held
here: rows asked of two versions must not answer for one another, and a call that applied
nothing can hold an answer standing on the wrong side of its gate.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, ClassVar

import pytest

from scripts.jev_practices import requalify
from scripts.jev_practices.experiments.rerank import search_trial
from scripts.jev_practices.requalify import (
    hidden_answers,
    parse_at,
    plan,
    rows_for,
    summarize,
    sweep,
    unaccounted_usages,
)
from scripts.jev_practices.requalify_readings import (
    PROPERTIES,
    Bench,
    Source,
    benches,
    rerank_of,
)
from scripts.rag_bench.common import DOCUMENT_RANK_BASE, LEXICAL_RANK_BASE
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
        assert ("psyche", "current") in asked
        # A retired usage is asked no more: its experiment stays, its bench left.
        assert "observers" not in {experiment for experiment, _variant in asked}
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

    def test_a_reading_declared_elsewhere_names_a_bench_or_an_observation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A usage its own bench sweeps, now also declared read by a reader that does not exist.
        elsewhere = {**requalify._READ_WITHOUT_A_SWEEP, JevUsage.MEMORY_PIN: "nowhere"}
        monkeypatch.setattr(f"{self._MODULE}._READ_WITHOUT_A_SWEEP", elsewhere)

        assert unaccounted_usages() == [JevUsage.MEMORY_PIN.value]

    def test_a_pass_is_refused_while_a_usage_has_no_reading(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        kept = [bench for bench in benches() if bench.name != "memory_pin"]
        monkeypatch.setattr(f"{self._MODULE}.benches", lambda: kept)
        monkeypatch.setattr("sys.argv", ["requalify", "--models", NEW, "--plan"])

        with pytest.raises(SystemExit, match=JevUsage.MEMORY_PIN.value):
            requalify.main()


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


def _question(
    useful: dict[str, float],
    gold: dict[str, bool],
    *,
    qid: str = "q",
    kind: str = "content",
    ranks: dict[str, int] | None = None,
    draw: int = 0,
) -> dict[str, Any]:
    """One question of the ``rerank`` experiment asked in one request (a batch row)."""
    keys = sorted(useful)
    answers: dict[str, Any] = {}
    for key in keys:
        answers[f"answers_{key}"] = {"type": "noul", "noul": useful[key]}
        answers[f"useful_{key}"] = {"type": "noul", "noul": useful[key]}
    meta = {
        "qid": qid,
        "kind": kind,
        "lang": "en",
        "pids": {key: f"{qid}.md#{key}" for key in keys},
        "ranks": ranks or {key: rank for rank, key in enumerate(keys, start=1)},
    }
    return _row(
        NEW, "batch25", "holdout", f"{qid}|batch25", draw, gold=gold, answers=answers, meta=meta
    )


class TestThePassageRerankingIsReadThroughItsReader:
    """Both reranking usages read a kept batch row through ``jev_rerank.read_rerank``."""

    @pytest.mark.parametrize("name", ["passage_rerank", "passage_rerank_observation"])
    def test_the_first_passage_served_is_counted_right_or_wrong(self, name: str) -> None:
        bench = _bench(name)
        right = _question({"p01": 0.2, "p02": 0.9}, {"p01": False, "p02": True})
        wrong = _question({"p01": 0.9, "p02": 0.4}, {"p01": False, "p02": True})
        assert bench.read(right, {})["first"].right == 1
        assert bench.read(wrong, {})["first"].wrong == 1
        assert bench.read(wrong, {})["five"].right == 1

    def test_a_passage_served_for_an_off_topic_message_is_a_wrong_decision(self) -> None:
        bench = _bench("passage_rerank")
        served = _question({"p01": 0.6}, {"p01": False})
        floored = _question({"p01": 0.1}, {"p01": False})
        assert bench.read(served, {})["five"].wrong == 1
        tally = bench.read(floored, {})["five"]
        assert (tally.wrong, tally.right, tally.open) == (0, 0, 0)

    def test_the_floor_read_is_the_level_given_for_the_usage(self) -> None:
        bench = _bench("passage_rerank")
        below = _question({"p01": 0.25}, {"p01": True})
        lowered = {JevUsage.PASSAGE_RERANK.value: {"useful": Decimal("0.20")}}
        assert bench.read(below, {})["five"].right == 0
        assert bench.read(below, lowered)["five"].right == 1

    def test_a_row_asked_in_another_order_than_the_product_s_places_is_refused(self) -> None:
        # The product gives its keys in the order of its places: read as it is, this row's
        # answer for p01 would land on the passage ranked first, p02.
        shuffled = _question(
            {"p01": 0.9, "p02": 0.1}, {"p01": True, "p02": False}, ranks={"p01": 2, "p02": 1}
        )
        with pytest.raises(ValueError, match="places"):
            _bench("passage_rerank").read(shuffled, {})

    def test_a_row_says_each_passage_s_road_by_its_rank(self) -> None:
        """The bench's files say the road by the rank: past a base a lexical candidate,
        past the next a document one. Neither was admitted: read as a search asked for,
        the floor still leaves them out, where the admitted passage under it is kept."""

        row = _question(
            {"p01": 0.1, "p02": 0.2, "p03": 0.15, "p04": 0.9},
            {"p01": False, "p02": False, "p03": False, "p04": True},
            ranks={
                "p01": 1,
                "p02": LEXICAL_RANK_BASE + 1,
                "p03": DOCUMENT_RANK_BASE + 1,
                "p04": DOCUMENT_RANK_BASE + 2,
            },
        )
        reading, right = rerank_of(row, {}, JevUsage.PASSAGE_RERANK, unasked=False)
        assert reading is not None
        assert len(reading.order) == 2 and reading.order[0] in right  # the document one, kept
        assert len(reading.floored) == 2  # the lexical candidate and the other document one
        unasked, _ = rerank_of(row, {}, JevUsage.PASSAGE_RERANK)
        assert unasked is not None and len(unasked.order) == 1 and len(unasked.floored) == 3

    def test_a_row_whose_lexical_candidates_precede_a_late_admitted_passage_is_read(self) -> None:
        """A pool past the nearest fifteen: the product places the lexical candidates
        before the sixteenth admitted passage, and the experiment keys them so."""
        from src.core.constants import JEV_PASSAGE_RERANK_NEAREST

        nearest = JEV_PASSAGE_RERANK_NEAREST
        ranks = {f"p{number:02d}": number for number in range(1, nearest + 1)}
        ranks[f"p{nearest + 1:02d}"] = LEXICAL_RANK_BASE + 1
        ranks[f"p{nearest + 2:02d}"] = nearest + 1
        useful = dict.fromkeys(ranks, 0.5)
        row = _question(useful, dict.fromkeys(ranks, False), ranks=ranks)
        reading, _ = rerank_of(row, {}, JevUsage.PASSAGE_RERANK)
        assert reading is not None and len(reading.order) == nearest + 2


class TestASearchIsAskedAndReadBackAsTheApplicationDoes:
    """The ``search5`` and ``search10`` variants: the product's own request, whole circle."""

    SEARCH: ClassVar[dict[str, Any]] = {
        "qid": "q",
        "kind": "anchored",
        "lang": "en",
        "split": "holdout",
        "question": "Q?",
        "limit": 10,
        "offered": [
            {"pid": "a#0", "rank": 1, "cos": 0.9, "gold": False, "text": "opening"},
            {"pid": "a#1", "rank": 2, "cos": 0.8, "gold": False, "text": "said twice"},
            {"pid": "b#0", "rank": 101, "cos": 0.4, "gold": False, "text": "said twice"},
            {"pid": "a#7", "rank": 201, "cos": 0.3, "gold": True, "text": "the answer"},
            {"pid": "a#8", "rank": 202, "cos": 0.2, "gold": False, "text": "beside it"},
        ],
    }

    def _row(self, useful: dict[str, float]) -> dict[str, Any]:
        trial = search_trial(self.SEARCH, "holdout")
        assert trial is not None
        assert set(trial.specs) == {f"{c}_{k}" for k in useful for c in ("answers", "useful")}
        answers = {
            f"{condition}_{key}": {"type": "noul", "noul": value}
            for key, value in useful.items()
            for condition in ("answers", "useful")
        }
        return _row(
            NEW, trial.variant, trial.split, trial.case, 0,
            gold=trial.gold, answers=answers, meta=trial.meta,
        )  # fmt: skip

    def test_the_state_is_the_one_the_application_sends(self) -> None:
        trial = search_trial(self.SEARCH, "holdout")
        assert trial is not None and trial.variant == "search10"
        assert trial.state == {
            "question": "Q?",
            "passages": {
                "p01": "opening",
                "p02": "said twice",
                "p03": "the answer",
                "p04": "beside it",
            },
        }
        assert trial.gold == {"p01": False, "p02": False, "p03": True, "p04": False}

    def test_every_passage_is_served_by_the_rule_of_its_road(self) -> None:
        """Under the floor, a search asked for keeps the two passages it admitted and
        neither the lexical twin nor the document candidate; the answer comes first."""
        row = self._row({"p01": 0.2, "p02": 0.1, "p03": 0.9, "p04": 0.05})
        asked, right = rerank_of(row, {}, JevUsage.PASSAGE_RERANK, unasked=False)
        unasked, _ = rerank_of(row, {}, JevUsage.PASSAGE_RERANK)
        assert asked is not None and unasked is not None
        assert len(asked.order) == 3 and {asked.order[0]} == right == set(unasked.order)
        assert len(asked.floored) == 2 and len(unasked.floored) == 4

    def test_a_text_held_twice_is_served_for_each_of_its_passages(self) -> None:
        row = self._row({"p01": 0.2, "p02": 0.8, "p03": 0.9, "p04": 0.05})
        reading, _ = rerank_of(row, {}, JevUsage.PASSAGE_RERANK)
        assert reading is not None and len(reading.order) == 3  # the answer, then both twins

    def test_a_text_held_twice_is_right_when_either_passage_is(self) -> None:
        """The words are the same: whichever of the two the gold names, the text answers."""
        offered = [
            {**passage, "gold": passage["pid"] == "b#0"} for passage in self.SEARCH["offered"]
        ]
        trial = search_trial({**self.SEARCH, "offered": offered}, "holdout")
        assert trial is not None
        assert trial.gold == {"p01": False, "p02": True, "p03": False, "p04": False}

    def test_a_search_that_offers_nothing_asks_nothing(self) -> None:
        assert search_trial({**self.SEARCH, "offered": []}, "holdout") is None


class TestTheRerankingFloorIsReadOnBothSides:
    """A version change re-reads what the floor removes and what it is for."""

    ROWS = (
        _question({"p01": 0.25, "p02": 0.9}, {"p01": True, "p02": False}, qid="a"),
        _question({"p01": 0.35, "p02": 0.9}, {"p01": True, "p02": False}, qid="a", draw=1),
        _question(
            {"p01": 0.6, "p02": 0.35}, {"p01": False, "p02": False}, qid="b", kind="offtopic"
        ),
    )

    def test_each_level_counts_the_good_passages_removed_and_the_off_topic_ones_served(
        self,
    ) -> None:
        levels = requalify.floor_levels(self.ROWS, JevUsage.PASSAGE_RERANK)
        assert levels["0.20"] == {"good_removed": 0, "offtopic_served": 2.0}
        assert levels["0.30"] == {"good_removed": 1, "offtopic_served": 2.0}
        assert levels["0.40"] == {"good_removed": 2, "offtopic_served": 1.0}
        assert levels["0.60"] == {"good_removed": 2, "offtopic_served": 1.0}

    def test_the_sides_are_the_good_passages_and_those_of_an_off_topic_message(self) -> None:
        bench = _bench("passage_rerank_observation")
        sides = requalify.two_sided(bench, self.ROWS)
        assert sides is not None
        holdout = sides["holdout"]
        # The non-answering passages of an answered question belong to neither side.
        assert (holdout["lowest_positive"], holdout["highest_negative"]) == (0.25, 0.6)
        assert (holdout["mean_move"], holdout["max_move"], holdout["draws"]) == (0.1, 0.1, 4)


def _message(
    answered: dict[str, float],
    *,
    needed: list[str],
    related: list[str] | None = None,
    case: str = "m",
    split: str = "calibration",
    draw: int = 0,
) -> dict[str, Any]:
    """One message of the ``memory_selection`` experiment: a Noul a fact of the person."""
    return _row(
        NEW,
        "in_mind",
        split,
        case,
        draw,
        gold={"needed": needed, "related": related or []},
        answers={f"q_{key}": {"type": "noul", "noul": value} for key, value in answered.items()},
        meta={"facts": {key: f"fact-{key}" for key in answered}},
    )


class TestTheMemorySelectionIsReadThroughItsReader:
    """A kept row is read through ``memory_selection.read_selection``."""

    def test_a_needed_fact_is_kept_or_left_aside(self) -> None:
        bench = _bench("memory_selection")
        level = float(gate(JevUsage.MEMORY_SELECTION, "in_mind").default)
        row = _message(
            {"m01": level, "m02": round(level - 0.01, 2), "m03": 0.9}, needed=["m01", "m02"]
        )

        read = bench.read(row, {})

        assert (read["needed"].right, read["needed"].wrong, read["needed"].open) == (1, 1, 2)
        assert read["added"].wrong == 1  # the third fact is unrelated, and kept

    def test_a_fact_of_the_subject_the_answer_can_do_without_is_neither(self) -> None:
        row = _message({"m01": 0.9, "m02": 0.9}, needed=["m01"], related=["m02"])

        read = _bench("memory_selection").read(row, {})

        assert (read["added"].wrong, read["added"].right) == (0, 1)

    def test_the_level_read_is_the_one_given_for_the_usage(self) -> None:
        bench = _bench("memory_selection")
        row = _message({"m01": 0.45}, needed=["m01"])
        lowered = {JevUsage.MEMORY_SELECTION.value: {"in_mind": Decimal("0.40")}}

        assert bench.read(row, {})["needed"].wrong == 1
        assert bench.read(row, lowered)["needed"].right == 1

    def test_a_row_keyed_otherwise_than_the_product_keys_is_refused(self) -> None:
        # Read as it is, each answer would land on another fact than the one it judged.
        row = _message({"a1": 0.9, "a2": 0.1}, needed=["a1"])

        with pytest.raises(ValueError, match="keys"):
            _bench("memory_selection").read(row, {})

    def test_a_larger_memory_is_read_in_the_order_of_its_keys(self) -> None:
        """Past ninety-nine facts a key grows a digit: read by number, never as text."""
        answered = {f"m{number:02d}": (0.9 if number == 100 else 0.1) for number in range(1, 101)}
        row = _message(answered, needed=["m100"])

        read = _bench("memory_selection").read(row, {})

        assert (read["needed"].right, read["added"].wrong) == (1, 0)

    def test_an_answer_the_transport_would_refuse_concludes_nothing(self) -> None:
        row = _message({"m01": 0.9}, needed=["m01"])
        row["answers"]["q_m01"] = {"type": "noul", "noul": 1.7}

        assert _bench("memory_selection").read(row, {}) == {}

    def test_only_the_corpora_the_level_was_set_on_are_asked_again(self) -> None:
        """The experiment also holds the names corpora and earlier candidates: a pass on
        another version pays for the shipped question on the level's own corpora."""
        (source,) = _bench("memory_selection").sources
        assert (source.exp, source.variant) == ("memory_selection", "in_mind")
        assert source.splits == frozenset({"calibration", "holdout", "fresh"})

        lines = [line for line in plan(NEW, 5) if "--exp memory_selection " in line]
        assert len(lines) == 1
        assert "--variants in_mind" in lines[0]
        assert "--split calibration,holdout,fresh" in lines[0]


class TestTheSelectionLevelIsReadOnBothSides:
    """A version change re-reads what a level misses and what it adds."""

    ROWS = (
        _message({"m01": 0.55, "m02": 0.35, "m03": 0.10}, needed=["m01"], case="a"),
        _message({"m01": 0.65, "m02": 0.35, "m03": 0.10}, needed=["m01"], case="a", draw=1),
        _message({"m01": 0.62, "m02": 0.20}, needed=[], related=["m02"], case="b"),
    )

    def test_each_level_counts_the_needed_facts_left_aside_and_the_unrelated_ones_added(
        self,
    ) -> None:
        levels = requalify.selection_levels(self.ROWS, JevUsage.MEMORY_SELECTION)

        assert levels["0.30"] == {
            "needed_left_aside": 0,
            "unrelated_added": 3,
            "unrelated_a_message": 1.0,
        }
        assert levels["0.40"] == {
            "needed_left_aside": 0,
            "unrelated_added": 1,
            "unrelated_a_message": 0.33,
        }
        assert levels["0.60"]["needed_left_aside"] == 1 and levels["0.60"]["unrelated_added"] == 1
        assert levels["0.65"] == {
            "needed_left_aside": 1,
            "unrelated_added": 0,
            "unrelated_a_message": 0.0,
        }
        assert levels["0.70"]["needed_left_aside"] == 2

    def test_the_sides_are_the_needed_facts_and_the_unrelated_ones(self) -> None:
        sides = requalify.two_sided(_bench("memory_selection"), self.ROWS)

        assert sides is not None
        read = sides["calibration"]
        # A fact of the message's subject the answer can do without belongs to neither.
        assert (read["lowest_positive"], read["highest_negative"]) == (0.55, 0.62)
        assert (read["mean_move"], read["max_move"], read["draws"]) == (0.0333, 0.1, 7)
