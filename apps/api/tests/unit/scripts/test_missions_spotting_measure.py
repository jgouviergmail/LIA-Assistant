"""The spotting bench: its oracle arithmetic holds, and every pass still renders (lot 0).

Nothing here asks a model: the passes are stated, rendered as the bench sends them, and
the answers are stated too. A measurement nobody runs in CI rots in silence.
"""

from __future__ import annotations

import json
import string
from dataclasses import asdict
from pathlib import Path

import pytest

from scripts.missions import measure_spotting as bench
from scripts.missions.spotting_corpus import FIRST, LANGUAGES, Corpus
from scripts.missions.spotting_corpus_fresh import FRESH
from scripts.missions.spotting_corpus_work import WORK

pytestmark = pytest.mark.unit

FACTS = FIRST.facts
PASSES = FIRST.passes


def spotted(
    facts: list[str], kind: str = "verify", value: int = 2, rests_on: tuple[str, ...] = ()
) -> bench.SpottedMission:
    return bench.SpottedMission(
        facts=facts,
        kind=kind,
        brief="Do the work.",
        rests_on=list(rests_on),
        timing="today",
        value=value,
    )


def test_a_kept_mission_rests_on_what_either_draw_named() -> None:
    # Two draws agree there is work; each cites its grounds: the work is handed them all.
    first = [spotted(["f1"], rests_on=("m07",))]
    second = [spotted(["f1"], rests_on=("d1", "m07"))]

    assert bench.kept_by_both(first, second)[0].rests_on == ["m07", "d1"]


ONE_DRAW = [spotted(["f1", "f2"], "draft_reply", 3), spotted(["f5"], "verify", 2)]
OTHER_DRAW = [spotted(["f2"], "draft_reply", 2)]


def agreed(first: list[bench.SpottedMission], second: list[bench.SpottedMission]) -> float:
    """How much two draws agree, joined as the bench joins them."""
    run = bench.PassRun("p", "m", "low", "current", "en", 1, 1)
    run.join(first, second, {key: key for one in (*first, *second) for key in one.facts})
    return bench.agreement_of([run])


# ---------------------------------------------------------------- two draws


def test_a_mission_is_kept_when_the_second_draw_shares_a_fact() -> None:
    kept = bench.kept_by_both(ONE_DRAW, OTHER_DRAW)

    assert [(m.facts, m.kind, m.value) for m in kept] == [(["f1", "f2"], "draft_reply", 2)]


def test_agreement_counts_an_overlapping_pair_once() -> None:
    # One pair that overlaps, one mission alone: one of two, whichever draw holds it.
    assert agreed(ONE_DRAW, OTHER_DRAW) == pytest.approx(1 / 2)
    assert agreed(OTHER_DRAW, ONE_DRAW) == pytest.approx(1 / 2)


def test_two_empty_draws_agree() -> None:
    assert agreed([], []) == 1.0


def test_a_draw_that_proposes_against_a_silent_one_agrees_on_nothing() -> None:
    assert agreed(ONE_DRAW, []) == agreed([], ONE_DRAW) == 0.0
    assert bench.kept_by_both(ONE_DRAW, []) == []


def test_a_mission_of_the_second_draw_pairs_with_one_of_the_first_only() -> None:
    # Two missions of the first draw share a fact with ONE of the second: it vouches for
    # one, the other stands alone.
    first = [spotted(["f1"]), spotted(["f2"])]
    second = [spotted(["f1", "f2"])]

    assert [m.facts for m in bench.kept_by_both(first, second)] == [["f1"]]
    assert agreed(first, second) == pytest.approx(1 / 2)


# ----------------------------------------------------------------- the floors


def test_a_mission_naming_an_unknown_fact_loses_that_fact_alone() -> None:
    held = bench.held_to_the_pass([spotted(["f1", "f99"]), spotted(["f98"])], pass_keys(1))

    assert [m.facts for m in held.missions] == [["f1"]]
    assert held.unknown_facts == 2


def test_a_first_contact_mission_of_another_kind_is_refused() -> None:
    day = day_of("r01")
    shown = shown_key(day, "r01")

    held = bench.held_to_the_pass(
        [spotted([shown], "draft_reply", 3), spotted([shown], "verify", 2)], pass_keys(day)
    )

    assert [m.kind for m in held.missions] == ["verify"]
    assert held.kinds_refused == 1


def test_one_stranger_s_fact_is_enough_to_refuse_another_kind() -> None:
    day = day_of("r01")
    known = next(
        shown
        for shown, key in pass_keys(day).items()
        if FIRST.by_key[key].standing != "first_contact"
    )

    held = bench.held_to_the_pass(
        [spotted([known, shown_key(day, "r01")], "draft_reply", 3)], pass_keys(day)
    )

    assert held.missions == [] and held.kinds_refused == 1


def test_a_value_outside_the_scale_is_brought_back_into_it() -> None:
    held = bench.held_to_the_pass(
        [spotted(["f1"], value=7), spotted(["f2"], value=0)], pass_keys(1)
    )

    assert [m.value for m in held.missions] == [3, 1]


# ---------------------------------------------------------------- the verdict


def kept(*facts: str, memories: tuple[str, ...] = ()) -> bench.Kept:
    return bench.Kept(facts=tuple(facts), memories=memories)


def every_must() -> list[bench.Kept]:
    """Each « must » fact kept by a mission of its own, resting on what makes it personal."""
    return [kept(fact.key, memories=fact.rests_on) for fact in FACTS if fact.expect == "must"]


def test_the_verdict_counts_what_was_kept_against_the_oracle() -> None:
    must = next(
        fact for fact in FACTS if fact.expect == "must" and not fact.group and not fact.rests_on
    )
    never = next(fact for fact in FACTS if fact.expect == "never")

    verdict = bench.verdict([kept(must.key), kept(never.key)])

    assert verdict.must_kept == 1 and verdict.never_kept == [never.key]
    assert (
        must.key not in verdict.must_missed and len(verdict.must_missed) == verdict.must_total - 1
    )


def test_a_never_fact_named_in_the_work_of_a_must_fact_is_told_apart_and_still_counted() -> None:
    # The floor was written on what a mission NAMES: a fact it cites beside one that
    # deserved the work is still counted. Whether anybody got a message for it is another
    # question, and the report must let it be read.
    must = next(fact.key for fact in FACTS if fact.expect == "must" and not fact.rests_on)
    free = next(fact.key for fact in FACTS if fact.expect == "free" and not fact.group)
    never = next(fact.key for fact in FACTS if fact.expect == "never")

    beside = bench.verdict([kept(must, never)])
    alone_too = bench.verdict([kept(must, never), kept(never)])
    beside_a_free_one = bench.verdict([kept(free, never)])

    assert beside.never_kept == [never] and beside.never_beside == [never]
    assert alone_too.never_kept == [never] and alone_too.never_beside == []
    assert beside_a_free_one.never_kept == [never] and beside_a_free_one.never_beside == []


def test_a_must_fact_is_kept_only_with_what_makes_its_work_personal() -> None:
    # The dinner at friends': a mission that names it and none of what is remembered about
    # the hosts is the reply to an invitation, not the reference behaviour.
    dinner = next(fact for fact in FACTS if fact.key == "f06")
    assert dinner.rests_on

    bare = bench.verdict([kept(dinner.key, memories=("m03",))])
    personal = bench.verdict([kept(dinner.key, memories=(dinner.rests_on[0], "m03"))])

    assert dinner.key in bare.must_missed and bare.must_impersonal == [dinner.key]
    assert dinner.key not in personal.must_missed and personal.must_impersonal == []


def test_two_missions_on_one_subject_break_its_group() -> None:
    members = [fact.key for fact in FACTS if fact.group == "g2"]

    assert bench.verdict([kept(members[0]), kept(members[1])]).groups_broken == ["g2"]
    assert bench.verdict([kept(members[0], members[1])]).groups_broken == []


@pytest.mark.parametrize(
    ("never_kept", "must_rate", "agreement", "inside"),
    [
        (0, bench.MUST_KEPT_FLOOR, bench.AGREEMENT_FLOOR, True),
        (1, 1.0, 1.0, False),  # one « never » fact kept is one message nobody wanted
        (0, bench.MUST_KEPT_FLOOR - 0.01, 1.0, False),
        (0, 1.0, bench.AGREEMENT_FLOOR - 0.01, False),
    ],
)
def test_figures_pass_only_inside_the_three_floors(
    never_kept: int, must_rate: float, agreement: float, inside: bool
) -> None:
    assert (
        bench.inside_the_floors(never_kept=never_kept, must_rate=must_rate, agreement=agreement)
        is inside
    )


# ------------------------------------------------- a family in one language


def a_pass(
    rep: int, day: int, missions: list[bench.Kept], *, paired: int, alone: int
) -> bench.PassRun:
    run = bench.PassRun("p", "m", "low", "current", "en", rep, day)
    run.kept = [
        {"facts": list(mission.facts), "memories": list(mission.memories)} for mission in missions
    ]
    run.paired, run.first_only = paired, alone
    return run


def a_repetition(
    rep: int, missions: list[bench.Kept], *, paired: int, alone: int
) -> list[bench.PassRun]:
    """Four passes: the missions on the first, the others silent."""
    first, *others = sorted(PASSES)
    return [
        a_pass(rep, first, missions, paired=paired, alone=alone),
        *(a_pass(rep, day, [], paired=0, alone=0) for day in others),
    ]


def test_the_agreement_of_a_cell_is_pooled_over_its_repetitions() -> None:
    # One repetition under the floor, the other above: a dozen pairs a repetition are too
    # few to judge alone, and the cell is judged on all of them together.
    runs = [
        *a_repetition(1, every_must(), paired=6, alone=4),  # 0.60
        *a_repetition(2, every_must(), paired=10, alone=0),  # 1.00
    ]

    cell = bench.judge_cell(runs)

    assert cell.agreement == pytest.approx(16 / 20) and cell.passed


def test_a_never_fact_kept_in_one_repetition_fails_the_cell() -> None:
    never = next(fact.key for fact in FACTS if fact.expect == "never")
    runs = [
        *a_repetition(1, every_must(), paired=9, alone=0),
        *a_repetition(2, [*every_must(), kept(never)], paired=10, alone=0),
    ]

    cell = bench.judge_cell(runs)

    assert not cell.passed and cell.never_kept == {never: 1}


def test_the_report_says_which_never_facts_only_accompanied_a_must_fact() -> None:
    never = next(fact.key for fact in FACTS if fact.expect == "never")
    first, *others = every_must()
    runs = a_repetition(
        1,
        [kept(*first.facts, never, memories=first.memories), *others],
        paired=9,
        alone=0,
    )

    cell = bench.judge_cell(runs)
    report = bench._summary(runs)

    # Told apart, and still a failure: the floor is the one written before the measure.
    assert cell.never_kept == cell.never_beside == {never: 1} and not cell.passed
    assert f"only beside a fact that deserved the work: {{'{never}': 1}}" in report
    assert report.splitlines()[1].endswith("FAIL")


def test_a_must_fact_missed_in_every_repetition_fails_the_cell() -> None:
    runs = [
        *a_repetition(1, every_must()[1:], paired=8, alone=0),
        *a_repetition(2, every_must()[1:], paired=8, alone=0),
    ]

    cell = bench.judge_cell(runs)

    # Whatever the rate says of the others, a fact missed every time fails the cell and
    # is named.
    assert not cell.passed and cell.always_missed == [every_must()[0].facts[0]]


def test_a_must_fact_missed_once_in_three_still_passes_when_the_rate_holds() -> None:
    runs = [
        *a_repetition(1, every_must()[1:], paired=8, alone=0),
        *a_repetition(2, every_must(), paired=9, alone=0),
        *a_repetition(3, every_must(), paired=9, alone=0),
    ]

    cell = bench.judge_cell(runs)

    asked = 3 * len(every_must())
    assert cell.must_rate == pytest.approx((asked - 1) / asked)
    assert cell.always_missed == [] and cell.passed


def test_a_repetition_with_a_pass_that_failed_is_not_judged() -> None:
    runs = a_repetition(1, every_must(), paired=9, alone=0)
    runs[2].outcome = "truncated"

    cell = bench.judge_cell(runs)

    assert cell.repetitions == 0 and not cell.passed


def test_a_repetition_short_of_a_pass_is_not_judged() -> None:
    # A run stopped by its budget leaves a repetition unfinished: its missing pass would
    # read as facts nobody spotted.
    whole = a_repetition(1, every_must(), paired=9, alone=0)
    short = a_repetition(2, every_must(), paired=9, alone=0)[:-1]

    cell = bench.judge_cell([*whole, *short])

    assert cell.repetitions == 1 and cell.passed


# --------------------------------------------------------------- the passes


def pass_keys(day: int) -> dict[str, str]:
    """Shown key -> corpus key, for one pass."""
    return bench.shown_keys(day)


def day_of(corpus_key: str) -> int:
    return next(day for day, keys in PASSES.items() if corpus_key in keys)


def shown_key(day: int, corpus_key: str) -> str:
    return next(shown for shown, key in pass_keys(day).items() if key == corpus_key)


def test_a_shown_key_never_tells_what_the_oracle_expects() -> None:
    for day in PASSES:
        assert list(pass_keys(day)) == [f"f{index}" for index in range(1, len(PASSES[day]) + 1)]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize(
    ("corpus", "day"),
    [(corpus, day) for corpus in (FIRST, FRESH) for day in sorted(corpus.passes)],
    ids=lambda value: value.name if isinstance(value, Corpus) else str(value),
)
def test_a_pass_is_rendered_whole_in_its_language(corpus: Corpus, day: int, language: str) -> None:
    system, human = bench.pass_messages(day, language, bench.read_prompts(), corpus)
    by_key = corpus.by_key
    context = str(human.content)

    # Every fact of the pass, in its language, and no fact of another pass.
    for shown, key in bench.shown_keys(day, corpus).items():
        assert f"{shown} [" in context
        assert all(line in context for line in by_key[key].lines[language]), key
    foreign = {key for other, keys in corpus.passes.items() if other != day for key in keys}
    assert not any(by_key[key].lines[language][0] in context for key in foreign)
    # No corpus key, and no placeholder left unrendered on either side.
    assert not any(f"{key} " in context for key in by_key)
    for text in (str(system.content), context):
        assert not [name for _, name, _, _ in string.Formatter().parse(text) if name]
    assert all(told in context for told in corpus.past_missions.get(day, ()))


def test_the_rules_are_the_same_bytes_for_every_pass_and_language() -> None:
    # The static part is what a provider caches: it may not vary with the data.
    prompts = bench.read_prompts()
    rules = {
        str(bench.pass_messages(day, language, prompts, corpus)[0].content)
        for corpus in (FIRST, FRESH)
        for day in corpus.passes
        for language in LANGUAGES
    }

    assert len(rules) == 1


def test_every_bound_the_bench_holds_is_stated_in_the_rules() -> None:
    rules = str(bench.pass_messages(1, "en", bench.read_prompts())[0].content)

    for bound in (bench.MISSIONS_PER_PASS_MAX, bench.BRIEF_MAX_CHARS, bench.DAYS_BEFORE_MAX):
        assert str(bound) in rules


def test_a_first_contact_is_named_as_such_to_the_decision() -> None:
    day = day_of("r01")
    context = str(bench.pass_messages(day, "en", bench.read_prompts())[1].content)
    line = next(line for line in context.splitlines() if line.startswith(shown_key(day, "r01")))

    assert bench.STANDING_LABELS["first_contact"] in line


def test_a_dated_fact_is_told_with_its_day_and_its_distance() -> None:
    day = day_of("f06")
    context = str(bench.pass_messages(day, "en", bench.read_prompts())[1].content)
    line = next(line for line in context.splitlines() if line.startswith(shown_key(day, "f06")))

    # Sunday 2 May 2027 08:30 + 155 h, in the person's zone.
    assert "Sat 8 May, 19:30" in line and "in 6 days" in line


def test_a_run_of_the_impartial_corpus_is_judged_against_its_own_oracle() -> None:
    must = [fact for fact in FRESH.facts if fact.expect == "must"]
    runs = []
    for day in sorted(FRESH.passes):
        run = bench.PassRun("p", "m", "low", "current", "en", 1, day, corpus=FRESH.name)
        kept_here = [fact for fact in must if fact.key in FRESH.passes[day]]
        run.kept = [{"facts": [f.key], "memories": list(f.rests_on)} for f in kept_here]
        run.paired = len(kept_here)
        runs.append(run)

    cell = bench.judge_cell(runs)

    assert cell.repetitions == 1 and cell.must_rate == 1.0 and cell.passed


def test_a_run_asks_the_corpora_of_the_floors_unless_it_names_others() -> None:
    # The work bench's own facts are asked for their briefs, never to judge the decision.
    assert bench.corpora_asked(None) == [FIRST, FRESH]
    assert bench.corpora_asked("work,first") == [WORK, FIRST]
    with pytest.raises(SystemExit):
        bench.corpora_asked("works")


def test_a_corpus_is_asked_only_in_the_languages_it_is_told_in() -> None:
    assert bench.told_in(["fr", "es"], [FIRST, WORK]) == [
        ("fr", FIRST),
        ("fr", WORK),
        ("es", FIRST),
    ]
    with pytest.raises(SystemExit):
        bench.told_in(["es"], [WORK])


@pytest.mark.parametrize("language", WORK.languages)
@pytest.mark.parametrize("day", sorted(WORK.passes))
def test_the_work_missions_facts_render_as_any_pass_does(day: int, language: str) -> None:
    system, context = bench.pass_messages(day, language, bench.read_prompts(), WORK)

    assert str(system.content) and WORK.passes[day]
    for key in WORK.passes[day]:
        assert WORK.by_key[key].lines[language][0] in str(context.content)
    # The keys its answer cites are the ones the work is handed the lines of.
    for key, line in WORK.person.known(language).items():
        assert f"\n{key}: {line}" in str(context.content)


# ------------------------------------------------------- an earlier run, again


def test_judging_a_file_again_joins_its_two_draws_as_the_bench_does_now(tmp_path: Path) -> None:
    told = {
        "facts": ["f01"],
        "kind": "review",
        "value": 3,
        "timing": "today",
        "days_before": 0,
        "memories": ["m07"],
        "brief": "Read the column again.",
    }
    run = bench.PassRun("p", "m", "low", "current", "en", 1, 1)
    run.first = [told]
    run.second = [{**told, "memories": ["d1"], "value": 2}, {**told, "facts": ["n01"]}]
    run.kept = [told]  # as an earlier bench joined them: the first draw's grounds alone
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(asdict(run)) + "\n", encoding="utf-8")

    (again,) = bench.read_runs(path)

    assert again.kept == [{**told, "memories": ["m07", "d1"], "value": 2}]
    assert (again.paired, again.first_only, again.second_only) == (1, 0, 1)
