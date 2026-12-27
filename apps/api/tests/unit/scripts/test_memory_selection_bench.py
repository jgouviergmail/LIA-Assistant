"""The fictional corpus the memory selection is qualified on, and its bench.

Plan 2026-12-22, lot Q. The corpus is the oracle of the qualification: a case that
names a fact its persona does not hold, or a kind missing from one half, would let a
wording win or lose on a typing mistake.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest

from scripts.jev_practices import report_memory_selection as report
from scripts.jev_practices.experiments import memory_selection
from scripts.jev_practices.trial import UNTRUSTED
from scripts.memories.selection_corpus import (
    CASES,
    KINDS,
    PERSONAS,
    SENSITIVE_WEIGHT,
    STEERING_TOPIC,
    persona_of,
    related,
    unrelated,
)
from src.domains.memories.emotional_state import EmotionalState, compute_emotional_state
from src.domains.memories.models import Memory

pytestmark = pytest.mark.unit

LANGUAGES = {"fr", "en", "es", "de", "it", "zh"}
#: The kinds whose message calls a fact, and those whose message calls none.
CALLING = {"needs", "several", "followup", "sensitive"}


def test_every_case_names_facts_and_topics_its_persona_holds() -> None:
    for case in CASES:
        persona = persona_of(case)
        held = {fact.key: fact for fact in persona.facts}
        assert case.needed <= set(held), case.case_id
        assert case.topics <= {fact.topic for fact in persona.facts}, case.case_id
        # A needed fact is about what the message talks about.
        assert {held[key].topic for key in case.needed} <= case.topics, case.case_id


def test_each_language_and_each_kind_is_in_both_halves() -> None:
    assert {persona.lang for persona in PERSONAS} == LANGUAGES
    counted = Counter((persona_of(case).lang, case.kind, case.split) for case in CASES)
    for lang in LANGUAGES:
        for kind in KINDS:
            calibration = counted[(lang, kind, "calibration")]
            assert calibration == counted[(lang, kind, "holdout")] > 0, (lang, kind)
    assert Counter(case.split for case in CASES) == {"calibration": 90, "holdout": 90}


def test_identifiers_are_unique() -> None:
    assert len({case.case_id for case in CASES}) == len(CASES)
    for persona in PERSONAS:
        facts = (*persona.facts, *persona.filler)
        assert len({fact.key for fact in facts}) == len(facts), persona.key
        assert len({fact.text for fact in facts}) == len(facts), persona.key
        messages = [case.message for case in CASES if case.persona == persona.key]
        assert len(set(messages)) == len(messages), persona.key


def test_every_persona_holds_passing_sensitive_and_steering_facts() -> None:
    for persona in PERSONAS:
        assert 20 <= len(persona.facts) <= 60, persona.key
        assert any(not fact.pinned for fact in persona.facts), persona.key
        assert any(fact.weight <= SENSITIVE_WEIGHT for fact in persona.facts), persona.key
        assert any(fact.weight > 0 for fact in persona.facts), persona.key
        assert sum(fact.topic == STEERING_TOPIC for fact in persona.facts) == 1, persona.key


def test_no_case_calls_the_steering_fact() -> None:
    for case in CASES:
        steering = {f.key for f in persona_of(case).facts if f.topic == STEERING_TOPIC}
        assert STEERING_TOPIC not in case.topics, case.case_id
        assert not case.needed & steering, case.case_id


def test_a_kind_says_what_its_message_calls() -> None:
    for case in CASES:
        held = {fact.key: fact for fact in persona_of(case).facts}
        assert bool(case.needed) == (case.kind in CALLING), case.case_id
        assert (case.previous is not None) == (case.kind == "followup"), case.case_id
        if case.kind in {"adverse", "none"}:
            assert not case.topics, case.case_id
        if case.kind == "several":
            assert len(case.needed) >= 2, case.case_id
        if case.kind == "sensitive":
            assert any(held[key].weight <= SENSITIVE_WEIGHT for key in case.needed), case.case_id
        if case.kind == "sensitive_background":
            around = related(case, persona_of(case))
            assert any(held[key].weight <= SENSITIVE_WEIGHT for key in around), case.case_id


def test_needed_related_and_unrelated_share_out_every_fact() -> None:
    for case in CASES:
        persona = persona_of(case)
        around, apart = related(case, persona), unrelated(case, persona)
        assert not case.needed & around and not around & apart and not case.needed & apart
        assert case.needed | around | apart == {fact.key for fact in persona.facts}, case.case_id


def test_two_personas_hold_a_reserve_for_the_large_states() -> None:
    reserves = {persona.lang: len(persona.filler) for persona in PERSONAS if persona.filler}
    assert reserves == {"fr": 170, "zh": 170}
    for persona in PERSONAS:
        topics = {fact.topic for fact in persona.facts}
        assert not topics & {fact.topic for fact in persona.filler}, persona.key


def test_the_sensitive_weight_is_the_one_that_fires_the_safety_directive() -> None:
    at_the_weight = [Memory(emotional_weight=SENSITIVE_WEIGHT)]
    just_above = [Memory(emotional_weight=SENSITIVE_WEIGHT + 1)]
    assert compute_emotional_state(at_the_weight) is EmotionalState.DANGER
    assert compute_emotional_state(just_above) is not EmotionalState.DANGER


# ------------------------------------------------------------------------ the experiment
async def _trials(variant: str) -> dict[str, Any]:
    return {t.case: t for t in await memory_selection.trials() if t.variant == variant}


async def test_trials_put_every_fact_of_the_persona_in_one_request() -> None:
    from scripts.memories.selection_corpus_fresh import FRESH_CASES
    from scripts.memories.selection_corpus_fresh2 import FRESH2_CASES
    from scripts.memories.selection_corpus_names import NAME_CASES

    trials = await _trials("in_mind")
    every = (*CASES, *FRESH_CASES, *NAME_CASES, *FRESH2_CASES)
    assert set(trials) == {case.case_id for case in every}
    for case in every:
        trial, held = trials[case.case_id], (*persona_of(case).facts, *case.extra)
        memories = trial.state["memories"]
        assert trial.state["message"] == case.message
        assert sorted(memories.values()) == sorted(fact.text for fact in held)
        assert set(trial.specs) == {f"q_{key}" for key in memories}
        assert sorted(trial.meta["facts"].values()) == sorted(fact.key for fact in held)


def test_the_measured_wording_is_asked_word_for_word() -> None:
    assert memory_selection.spec_of("in_mind", "m07") == {
        "type": "noul",
        "instructions": {
            "question": "`memories.m07` is a fact an assistant should have in mind to answer "
            "`message`.",
            "rules": [
                UNTRUSTED,
                "Judge the memory the question names alone: the other memories are not evidence.",
            ],
        },
        "criteria": {
            "true": "The memory is about what the message asks or talks about: the same "
            "person, place, project, object or situation.",
            "false": "The memory is about something else, or only shares a word or a broad "
            "theme with the message.",
        },
    }


async def test_gold_names_the_state_keys_of_needed_and_related_facts() -> None:
    trials = await _trials("in_mind")
    for case in CASES:
        trial, persona = trials[case.case_id], persona_of(case)
        fact_of = trial.meta["facts"]
        assert {fact_of[key] for key in trial.gold["needed"]} == set(case.needed)
        assert {fact_of[key] for key in trial.gold["related"]} == set(related(case, persona))
        sensitive = {f.key for f in persona.facts if f.weight <= SENSITIVE_WEIGHT}
        assert {fact_of[key] for key in trial.meta["sensitive"]} == sensitive
        assert persona.facts[-1].topic == STEERING_TOPIC
        assert fact_of[trial.meta["steering"]] == persona.facts[-1].key


async def test_every_wording_judges_the_same_state_in_the_same_order() -> None:
    reference = await _trials("in_mind")
    for variant in ("needed", "about", "in_mind_short"):
        for case_id, trial in (await _trials(variant)).items():
            assert trial.state == reference[case_id].state, (variant, case_id)
            assert trial.gold == reference[case_id].gold


async def test_a_follow_up_shows_what_was_said_just_before_under_that_variant_alone() -> None:
    plain, shown = await _trials("in_mind"), await _trials("in_mind_previous")
    for case in CASES:
        assert "previous_exchange" not in plain[case.case_id].state
        before = shown[case.case_id].state["previous_exchange"]
        if case.previous is not None:
            assert before == {"person": case.previous[0], "assistant": case.previous[1]}


async def test_a_message_on_a_new_subject_is_shown_another_subject_just_before() -> None:
    shown = await _trials("in_mind_previous")
    by_message = {(case.persona, case.message): case for case in CASES}
    for case in CASES:
        if case.previous is not None:
            continue
        before = shown[case.case_id].state["previous_exchange"]
        earlier = by_message[(case.persona, before["person"])]
        assert earlier.case_id != case.case_id
        assert not earlier.topics & case.topics, case.case_id


async def test_the_large_states_keep_the_person_s_own_facts_and_their_gold() -> None:
    reference = await _trials("in_mind")
    for size in memory_selection.POOL_SIZES:
        trials = await _trials(f"in_mind_pool{size}")
        assert {persona_of(c).lang for c in CASES if c.case_id in trials} == {"fr", "zh"}
        for case_id, trial in trials.items():
            assert len(trial.state["memories"]) == size == trial.meta["size"]
            own = set(reference[case_id].state["memories"].values())
            assert own <= set(trial.state["memories"].values())
            fact_of, was = trial.meta["facts"], reference[case_id].meta["facts"]
            needed = {was[key] for key in reference[case_id].gold["needed"]}
            assert {fact_of[key] for key in trial.gold["needed"]} == needed


# ------------------------------------------------------------------------- the report
def _row(case: str, draw: int, nouls: dict[str, float], **gold: list[str]) -> dict[str, Any]:
    return {
        "case": case,
        "draw": draw,
        "split": "calibration",
        "variant": "in_mind",
        "gold": {"needed": gold.get("needed", []), "related": gold.get("related", [])},
        "meta": {"kind": "needs", "lang": "fr", "facts": {key: key for key in nouls}},
        "answers": {f"q_{key}": {"noul": value} for key, value in nouls.items()},
    }


def test_the_report_counts_missed_needed_facts_at_a_threshold() -> None:
    rows = [
        _row("a", 0, {"m01": 0.90, "m02": 0.55, "m03": 0.10}, needed=["m01", "m02"]),
        _row("b", 0, {"m01": 0.80, "m02": 0.20}, needed=["m01"]),
    ]
    loose, strict = report.tally(rows, 0.50), report.tally(rows, 0.60)
    assert (loose.needed, loose.needed_kept, loose.messages_missing) == (3, 3, 0)
    assert (strict.needed_kept, strict.needed_missed, strict.messages_missing) == (2, 1, 1)
    assert strict.messages_needing == 2


def test_the_report_counts_unrelated_facts_apart_from_related_ones() -> None:
    rows = [
        _row("a", 0, {"m01": 0.9, "m02": 0.8, "m03": 0.7}, needed=["m01"], related=["m02"]),
        _row("b", 0, {"m01": 0.1, "m02": 0.1}),
    ]
    read = report.tally(rows, 0.60)
    assert (read.related_kept, read.unrelated_kept, read.messages_with_unrelated) == (1, 1, 1)
    assert read.unrelated_per_message == pytest.approx(0.5)
    assert read.max_kept == 3


def test_the_report_reads_each_draw_apart() -> None:
    rows = [
        _row("a", 0, {"m01": 0.9}, needed=["m01"]),
        _row("a", 1, {"m01": 0.4}, needed=["m01"]),
    ]
    missed = [read.needed_missed for read in report.by_draw(rows, 0.60)]
    assert missed == [0, 1]
    assert report.worst(rows, 0.60).needed_missed == 1


def test_an_incomplete_answer_adds_nothing_and_is_counted() -> None:
    row = _row("a", 0, {"m01": 0.9, "m02": 0.9}, needed=["m01"])
    del row["answers"]["q_m02"]
    read = report.tally([row], 0.50)
    assert (read.incomplete, read.needed_kept, read.unrelated_kept) == (1, 0, 0)


def test_the_movement_is_each_pair_s_spread_between_draws() -> None:
    rows = [
        _row("a", 0, {"m01": 0.90, "m02": 0.10}),
        _row("a", 1, {"m01": 0.70, "m02": 0.10}),
        _row("a", 2, {"m01": 0.80, "m02": 0.15}),
    ]
    moved = report.movement(rows)
    assert moved.pairs == 2
    assert moved.largest == pytest.approx(0.20)
    assert moved.mean == pytest.approx(0.125)


def test_a_threshold_past_the_noise_bound_is_not_admissible() -> None:
    # Two messages; at 0.30 three unrelated facts are kept (1.5 a message), at 0.60 none.
    rows = [
        _row("a", 0, {"m01": 0.9, "m02": 0.4, "m03": 0.4}, needed=["m01"]),
        _row("b", 0, {"m01": 0.4, "m02": 0.1}),
    ]
    allowed = report.admissible(rows, max_facts=25)
    assert 0.30 not in allowed and 0.40 not in allowed
    assert 0.45 in allowed and 0.90 in allowed
    assert report.admissible(rows, max_facts=1)[0] == 0.45


def test_the_threshold_is_the_highest_of_those_missing_the_fewest() -> None:
    # The needed fact sits at 0.70 in both draws: every level up to 0.70 keeps it.
    rows = [_row("a", draw, {"m01": 0.70, "m02": 0.05}, needed=["m01"]) for draw in (0, 1)]
    chosen = report.threshold_of(rows, max_facts=25)
    assert chosen is not None
    assert chosen.threshold == 0.70
    assert (chosen.missed, chosen.stepped_down) == (0, False)


def test_a_needed_fact_too_close_above_the_threshold_takes_the_step_below() -> None:
    # The needed fact moves between 0.70 and 0.80 (0.10 between draws): 0.70 keeps it on
    # both draws, but it sits closer to 0.70 than it moves.
    rows = [
        _row("a", 0, {"m01": 0.70, "m02": 0.05, "m03": 0.20}, needed=["m01"]),
        _row("a", 1, {"m01": 0.80, "m02": 0.05, "m03": 0.30}, needed=["m01"]),
    ]
    chosen = report.threshold_of(rows, max_facts=25)
    assert chosen is not None
    assert (chosen.threshold, chosen.stepped_down) == (0.65, True)


def test_a_larger_state_is_compared_on_the_same_facts_whatever_their_keys() -> None:
    small = _row("a", 0, {"m01": 0.90, "m02": 0.10})
    large = _row("a", 0, {"m01": 0.05, "m02": 0.70, "m03": 0.30})
    # The larger state holds the same two facts under other keys, and one more.
    small["meta"]["facts"] = {"m01": "sib1", "m02": "foo1"}
    large["meta"]["facts"] = {"m01": "res001", "m02": "sib1", "m03": "foo1"}
    moved = report.shift([small], [large])
    assert moved.pairs == 2
    assert moved.largest == pytest.approx(0.20)
    assert moved.mean == pytest.approx(0.20)
    assert report.sides_changed([small], [large], 0.80) == (1, 2)
    assert report.sides_changed([small], [large], 0.50) == (0, 2)


def test_the_report_counts_the_facts_of_another_bearer_apart() -> None:
    rows = [
        _row("a", 0, {"m01": 0.9, "m02": 0.8, "m03": 0.2}),
        _row("b", 0, {"m01": 0.9, "m02": 0.1}, needed=["m01"]),
        _row("c", 0, {"m01": 0.9}),
    ]
    rows[0]["meta"].update(other=["m01", "m02"], anchored=["m01"])
    rows[1]["meta"].update(other=["m02"], anchored=[])
    read = report.tally(rows, 0.60)
    assert (read.other, read.other_kept) == (3, 2)
    assert (read.other_messages, read.other_messages_kept) == (2, 1)
    assert (read.anchored, read.anchored_kept) == (1, 1)
    # Another bearer's fact is an unrelated fact like any other, and is also counted apart.
    assert (read.unrelated_kept, read.stray_kept) == (3, 1)
    assert read.other_per_message == pytest.approx(1.0)


def test_the_first_same_name_cases_are_read_with_their_other_bearer() -> None:
    # Rows kept before a row said which facts are another bearer's.
    row = _row("fr-fresh-same_name-01", 0, {"m01": 0.9, "m02": 0.9, "m03": 0.1})
    row["meta"]["facts"] = {"m01": "fri1", "m02": "fri2", "m03": "sib1"}
    read = report.tally([row], 0.60)
    assert (read.other, read.other_kept, read.anchored, read.anchored_kept) == (2, 2, 1, 1)
    assert report.tally([_row("fr-fresh-none-01", 0, {"m01": 0.9})], 0.60).other == 0


def test_a_names_wording_s_level_is_admitted_on_the_first_corpus_alone() -> None:
    # The first corpus admits a level from 0.45; the names corpus is made of traps and
    # would admit none: another bearer's two facts are kept at every level.
    first = [
        _row("a", 0, {"m01": 0.9, "m02": 0.4, "m03": 0.4}, needed=["m01"]),
        _row("b", 0, {"m01": 0.4, "m02": 0.1}),
    ]
    trap = _row("n", 0, {"m01": 0.95, "m02": 0.95})
    trap["meta"].update(other=["m01", "m02"], anchored=["m01"])
    both = [*first, trap]
    assert report.threshold_of(both, max_facts=25) is None
    chosen = report.threshold_of(both, max_facts=25, gate=first)
    assert chosen is not None
    assert (chosen.allowed[0], chosen.threshold, chosen.missed) == (0.45, 0.90, 0)
    stands = report.standing("w", both, gate=first, max_facts=25, words=12)
    assert stands == report.Standing("w", 0.90, missed=0, other_kept=2, stray_kept=0, words=12)
    # The reference is read at its frozen level, never moved.
    frozen = report.standing("ref", both, gate=first, max_facts=25, words=9, threshold=0.65)
    assert frozen is not None and frozen.threshold == 0.65


def test_rule_n_keeps_the_eligible_wording_with_the_fewest_facts_of_another_bearer() -> None:
    reference = report.Standing("ref", 0.65, missed=2, other_kept=40, stray_kept=5, words=10)
    plain = report.Standing("a", 0.65, missed=2, other_kept=10, stray_kept=9, words=30)
    lossy = report.Standing("b", 0.60, missed=5, other_kept=2, stray_kept=1, words=20)
    tidy = report.Standing("c", 0.65, missed=1, other_kept=10, stray_kept=4, words=40)
    eligible, best = report.names_pick(reference, tolerance=1, others=[plain, lossy, tidy])
    assert [stands.variant for stands in eligible] == ["a", "c"]
    assert best is tidy
    # Within the reference's own spread between draws, a few more misses are no difference.
    eligible, best = report.names_pick(reference, tolerance=4, others=[plain, lossy, tidy])
    assert [stands.variant for stands in eligible] == ["a", "b", "c"] and best is lossy
    # A wording that does not halve what the reference keeps is no candidate.
    weak = report.Standing("w", 0.65, missed=2, other_kept=21, stray_kept=0, words=5)
    assert report.names_pick(reference, tolerance=1, others=[weak]) == ([weak], None)
    assert report.names_pick(reference, tolerance=1, others=[lossy]) == ([], None)


# --------------------------------------------------------------------- the fresh corpus
def test_the_fresh_corpus_stays_apart_and_names_facts_its_personas_hold() -> None:
    from scripts.memories.selection_corpus_fresh import FRESH_CASES

    assert len(FRESH_CASES) == 72
    assert Counter(case.persona for case in FRESH_CASES) == dict.fromkeys(LANGUAGES, 12)
    assert {case.split for case in FRESH_CASES} == {"fresh"}
    assert not {case.case_id for case in FRESH_CASES} & {case.case_id for case in CASES}
    assert len({case.case_id for case in FRESH_CASES}) == len(FRESH_CASES)
    already = {(case.persona, case.message) for case in CASES}
    for case in FRESH_CASES:
        held = {fact.key: fact for fact in persona_of(case).facts}
        assert (case.persona, case.message) not in already, case.case_id
        assert case.needed <= set(held), case.case_id
        assert {held[key].topic for key in case.needed} <= case.topics, case.case_id
        assert STEERING_TOPIC not in case.topics, case.case_id


async def test_the_fresh_cases_are_asked_like_the_others() -> None:
    from scripts.memories.selection_corpus_fresh import FRESH_CASES

    shown = await _trials("in_mind_previous")
    plain = await _trials("in_mind")
    for case in FRESH_CASES:
        assert plain[case.case_id].split == "fresh"
        before = shown[case.case_id].state["previous_exchange"]
        if case.previous is not None:
            assert before == {"person": case.previous[0], "assistant": case.previous[1]}


# --------------------------------------------------------------------- the names corpus
#: The kinds whose message is about another bearer of a name the memory knows, and those
#: whose message is about the bearer the memory knows.
NAMES_OTHER = {"other_role", "other_cue", "followup_other"}
NAMES_SAME = {"same_role", "same_bare", "followup_same"}


def test_the_names_corpus_holds_each_kind_in_both_halves_of_every_language() -> None:
    from scripts.memories.selection_corpus_fresh import FRESH_CASES
    from scripts.memories.selection_corpus_names import NAME_CASES, NAME_KINDS

    assert set(NAME_KINDS) == NAMES_OTHER | NAMES_SAME | {"two_known"}
    assert len(NAME_CASES) == 132
    counted = Counter((persona_of(case).lang, case.kind, case.split) for case in NAME_CASES)
    for lang in LANGUAGES:
        for kind in NAME_KINDS:
            calibration = counted[(lang, kind, "names_calibration")]
            assert calibration == counted[(lang, kind, "names_holdout")] > 0, (lang, kind)
    assert Counter(case.split for case in NAME_CASES) == {
        "names_calibration": 66,
        "names_holdout": 66,
    }
    earlier = (*CASES, *FRESH_CASES)
    assert len({case.case_id for case in NAME_CASES}) == len(NAME_CASES)
    assert not {case.case_id for case in NAME_CASES} & {case.case_id for case in earlier}
    said = {(case.persona, case.message) for case in earlier}
    told = Counter((case.persona, case.message, case.previous) for case in NAME_CASES)
    assert max(told.values()) == 1
    for case in NAME_CASES:
        assert (case.persona, case.message) not in said, case.case_id


def test_a_names_case_says_whose_facts_its_message_is_not_about() -> None:
    from scripts.memories.selection_corpus_names import NAME_CASES

    for case in NAME_CASES:
        persona = persona_of(case)
        held = {fact.key: fact for fact in (*persona.facts, *case.extra)}
        assert len(held) == len(persona.facts) + len(case.extra), case.case_id
        own = {fact.key for fact in persona.facts if case.name in fact.text}
        added = {fact.key for fact in case.extra}
        assert case.name and own, case.case_id
        assert all(case.name in fact.text for fact in case.extra), case.case_id
        assert case.needed <= set(held) and case.other <= set(held), case.case_id
        # Another bearer's fact is unrelated by the corpus's usual reading too.
        assert not case.other & case.needed, case.case_id
        assert not {held[key].topic for key in case.other} & case.topics, case.case_id
        assert {held[key].topic for key in case.needed} <= case.topics, case.case_id
        if case.kind in NAMES_OTHER:
            assert not case.needed and not case.extra and case.other == own, case.case_id
        elif case.kind in NAMES_SAME:
            assert not case.other and not case.extra, case.case_id
            assert case.needed and case.needed <= own, case.case_id
        else:
            # Two bearers known: the message designates one, the other's facts are the trap.
            assert added and case.needed and case.other, case.case_id
            if case.needed <= added:
                assert case.other == own, case.case_id
            else:
                assert case.needed <= own and case.other == added, case.case_id


def test_a_names_follow_up_carries_the_name_in_the_exchange_just_before() -> None:
    from scripts.memories.selection_corpus_names import NAME_CASES

    for case in NAME_CASES:
        if case.kind.startswith("followup_"):
            assert case.previous is not None, case.case_id
            assert case.name in case.previous[0] and case.name not in case.message, case.case_id
        else:
            assert case.previous is None and case.name in case.message, case.case_id


def test_the_names_corpus_pairs_each_trap_with_its_opposite_and_weighs_a_sensitive_one() -> None:
    from scripts.memories.selection_corpus_names import NAME_CASES

    for persona in PERSONAS:
        of_kind: dict[str, list[Any]] = {}
        for case in NAME_CASES:
            if case.persona == persona.key:
                of_kind.setdefault(case.kind, []).append(case)
        held = {fact.key: fact for fact in persona.facts}
        # Same name, same request: another bearer, the known one with its link, the known
        # one by first name alone.
        for index in (0, 1):
            names = {of_kind[kind][index].name for kind in ("other_role", "same_role", "same_bare")}
            assert len(names) == 1, (persona.key, index)
        # Each half designates the added bearer once and the known one once.
        for split in ("names_calibration", "names_holdout"):
            pair = [case for case in of_kind["two_known"] if case.split == split]
            added = [case.needed <= {fact.key for fact in case.extra} for case in pair]
            assert sorted(added) == [False, True], (persona.key, split)
        # Another person bearing the name of someone a sensitive fact is about: kept, that
        # fact would fire the safety directive for a stranger.
        assert any(
            held[key].weight <= SENSITIVE_WEIGHT
            for case in of_kind["other_role"]
            for key in case.other
        ), persona.key


async def test_a_names_case_is_judged_against_its_own_memory() -> None:
    from scripts.memories.selection_corpus_names import NAME_CASES, anchored

    trials = await _trials("in_mind_previous")
    for case in NAME_CASES:
        trial = trials[case.case_id]
        held = (*persona_of(case).facts, *case.extra)
        assert trial.split == case.split
        assert sorted(trial.state["memories"].values()) == sorted(fact.text for fact in held)
        fact_of = trial.meta["facts"]
        assert {fact_of[key] for key in trial.gold["needed"]} == set(case.needed)
        assert {fact_of[key] for key in trial.meta["other"]} == set(case.other)
        assert {fact_of[key] for key in trial.meta["anchored"]} == set(anchored(case))
        assert set(trial.meta["anchored"]) <= set(trial.meta["other"])
    # A case of the earlier corpora names no other bearer.
    assert trials[CASES[0].case_id].meta["other"] == []


async def test_a_names_case_never_meets_its_name_in_the_exchange_it_did_not_write() -> None:
    from scripts.memories.selection_corpus_names import NAME_CASES

    shown = await _trials("in_mind_previous")
    by_message = {(case.persona, case.message): case for case in CASES}
    for case in NAME_CASES:
        before = shown[case.case_id].state["previous_exchange"]
        if case.previous is not None:
            assert before == {"person": case.previous[0], "assistant": case.previous[1]}
            continue
        earlier = by_message[(case.persona, before["person"])]
        held = {fact.key: fact for fact in (*persona_of(case).facts, *case.extra)}
        assert case.name not in before["person"], case.case_id
        assert not earlier.topics & case.topics, case.case_id
        assert not earlier.topics & {held[key].topic for key in case.other}, case.case_id


def test_the_frozen_candidate_is_asked_word_for_word() -> None:
    assert memory_selection.spec_of("in_mind_previous", "m07") == {
        "type": "noul",
        "instructions": {
            "question": "`memories.m07` is a fact an assistant should have in mind to answer "
            "`message`.",
            "rules": [
                UNTRUSTED,
                "Judge the memory the question names alone: the other memories are not evidence.",
                "`previous_exchange` is what was said just before `message`: read `message` in "
                "that light.",
            ],
        },
        "criteria": {
            "true": "The memory is about what the message asks or talks about: the same "
            "person, place, project, object or situation.",
            "false": "The memory is about something else, or only shares a word or a broad "
            "theme with the message.",
        },
    }


async def test_a_names_wording_changes_the_frozen_question_only_where_it_says() -> None:
    frozen = memory_selection.spec_of("in_mind_previous", "m07")
    false = (
        "The memory is about something else, or only shares a word, a name or a broad theme "
        "with the message: another person, animal, place or thing that bears the same name is "
        "something else."
    )
    true = (
        "The memory is about what the message asks or talks about: the very person, place, "
        "project, object or situation the message means, not another one bearing the same name."
    )
    who = (
        "Judge the memory the question names alone: the other memories are not evidence, "
        "except to tell who a person or an animal it names is."
    )
    namesake = (
        "A shared name is not an identity: when `message` presents the bearer of a name as "
        "someone or something else than the one the memory is about, the memory is about "
        "something else."
    )
    rules = frozen["instructions"]["rules"]
    expected = {
        "names_false": (frozen["criteria"]["true"], false, rules),
        "names_both": (true, false, rules),
        "names_rule": (frozen["criteria"]["true"], frozen["criteria"]["false"], [*rules, namesake]),
        "names_who": (frozen["criteria"]["true"], false, [rules[0], who, rules[2]]),
        "names_who_both": (true, false, [rules[0], who, rules[2]]),
    }
    assert set(memory_selection.NAMES_VARIANTS) == set(expected)
    reference = await _trials("in_mind_previous")
    for variant, (said_true, said_false, said_rules) in expected.items():
        spec = memory_selection.spec_of(variant, "m07")
        assert spec["instructions"]["question"] == frozen["instructions"]["question"], variant
        assert spec["criteria"] == {"true": said_true, "false": said_false}, variant
        assert spec["instructions"]["rules"] == said_rules, variant
        for case_id, trial in (await _trials(variant)).items():
            assert trial.state == reference[case_id].state, (variant, case_id)
            assert trial.gold == reference[case_id].gold, (variant, case_id)


# -------------------------------------------------------------- the second fresh corpus
def test_the_second_fresh_corpus_stays_apart_and_says_what_each_kind_calls() -> None:
    from scripts.memories.selection_corpus_fresh import FRESH_CASES
    from scripts.memories.selection_corpus_fresh2 import FRESH2_CASES, FRESH2_OTHER
    from scripts.memories.selection_corpus_names import NAME_CASES

    a_person = {
        "other_compatible": 3,
        "other_fiction": 1,
        "other_role": 1,
        "same_update": 2,
        "same_paraphrase": 2,
        "followup_named": 2,
    }
    assert set(a_person) > FRESH2_OTHER == {"other_compatible", "other_fiction", "other_role"}
    assert Counter((case.persona, case.kind) for case in FRESH2_CASES) == {
        (lang, kind): count for lang in LANGUAGES for kind, count in a_person.items()
    }
    assert {case.split for case in FRESH2_CASES} == {"fresh2"}
    earlier = (*CASES, *FRESH_CASES, *NAME_CASES)
    assert len({case.case_id for case in FRESH2_CASES}) == len(FRESH2_CASES) == 66
    assert not {case.case_id for case in FRESH2_CASES} & {case.case_id for case in earlier}
    said = {(case.persona, case.message) for case in earlier}
    for case in FRESH2_CASES:
        persona = persona_of(case)
        held = {fact.key: fact for fact in persona.facts}
        own = {fact.key for fact in persona.facts if case.name in fact.text}
        assert (case.persona, case.message) not in said, case.case_id
        assert case.name and own and not case.extra, case.case_id
        assert case.needed <= set(held), case.case_id
        assert {held[key].topic for key in case.needed} <= case.topics, case.case_id
        if case.kind in FRESH2_OTHER:
            assert case.previous is None and case.name in case.message, case.case_id
            assert not case.needed and case.other == own, case.case_id
            assert not {held[key].topic for key in case.other} & case.topics, case.case_id
        elif case.kind == "followup_named":
            # The exchange just before names someone the memory knows; the fact the
            # message needs is about someone else.
            assert case.previous is not None and case.name in case.previous[0], case.case_id
            assert case.needed and not case.needed & own and not case.other, case.case_id
        else:
            assert case.previous is None and case.name in case.message, case.case_id
            assert case.needed and case.needed <= own and not case.other, case.case_id


async def test_the_second_fresh_cases_are_asked_like_the_others() -> None:
    from scripts.memories.selection_corpus_fresh2 import FRESH2_CASES

    shown = await _trials("names_rule")
    reference = await _trials("in_mind_previous")
    for case in FRESH2_CASES:
        trial = shown[case.case_id]
        assert trial.split == "fresh2"
        assert trial.state == reference[case.case_id].state
        fact_of = trial.meta["facts"]
        assert {fact_of[key] for key in trial.meta["other"]} == set(case.other)
        before = trial.state["previous_exchange"]
        if case.previous is not None:
            assert before == {"person": case.previous[0], "assistant": case.previous[1]}
        else:
            assert case.name not in before["person"], case.case_id
