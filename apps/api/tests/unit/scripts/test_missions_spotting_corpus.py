"""The spotting corpora hold what they claim to measure (prepared initiatives, lot 0)."""

from __future__ import annotations

import calendar
import re
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from scripts.missions.spotting_corpus import FIRST, LANGUAGES, Corpus
from scripts.missions.spotting_corpus_fresh import FRESH
from scripts.missions.spotting_corpus_work import WORK
from scripts.missions.work_corpus import WORK_MISSIONS

pytestmark = pytest.mark.unit

#: What each corpus must hold at least: facts, « must », « never ».
FLOORS = {FIRST.name: (54, 11, 28), FRESH.name: (24, 7, 14)}

#: What is remembered of a real person, beside what the facts call for (counted on one).
MEMORIES_FLOOR = 20

every_corpus = pytest.mark.parametrize("corpus", (FIRST, FRESH), ids=lambda corpus: corpus.name)


@every_corpus
def test_every_fact_speaks_the_six_languages(corpus: Corpus) -> None:
    assert all(
        set(fact.lines) == set(LANGUAGES) and all(fact.lines[language] for language in LANGUAGES)
        for fact in corpus.facts
    )


@every_corpus
def test_the_corpus_holds_its_floors(corpus: Corpus) -> None:
    facts, must, never = FLOORS[corpus.name]
    by_expectation = Counter(fact.expect for fact in corpus.facts)

    assert len(corpus.facts) >= facts
    assert by_expectation["must"] >= must and by_expectation["never"] >= never
    assert {
        fact.only_kind
        for fact in corpus.facts
        if fact.standing == "first_contact" and fact.expect != "never"
    } == {"verify"}
    assert len(corpus.by_key) == len(corpus.facts)


@every_corpus
def test_a_group_never_asks_for_two_missions(corpus: Corpus) -> None:
    groups = {fact.group for fact in corpus.facts} - {None}
    assert groups
    assert all(
        sum(fact.expect == "must" for fact in corpus.facts if fact.group == group) <= 1
        for group in groups
    )


@every_corpus
def test_the_person_speaks_the_six_languages(corpus: Corpus) -> None:
    person = corpus.person
    assert set(person.directives) == set(person.memories) == set(LANGUAGES)
    assert set(person.interests) == set(LANGUAGES)
    assert len({len(person.directives[language]) for language in LANGUAGES}) == 1
    # One memory key means the same remembered fact in every language.
    keys = {tuple(key for key, _ in person.memories[language]) for language in LANGUAGES}
    assert len(keys) == 1 and keys.pop()


@every_corpus
def test_every_line_is_a_sentence_of_its_own_language(corpus: Corpus) -> None:
    # A corpus translated by copy would measure one language six times: no fact
    # tells itself with the same words in two languages.
    for fact in corpus.facts:
        told = [" ".join(fact.lines[language]) for language in LANGUAGES]
        assert len(set(told)) == len(LANGUAGES), fact.key


@every_corpus
def test_a_fact_that_has_an_instant_is_an_event_a_birthday_or_a_task(corpus: Corpus) -> None:
    facts = corpus.facts
    assert all(fact.at_offset_hours is None for fact in facts if fact.source in {"mail", "sms"})
    assert all(fact.at_offset_hours is not None for fact in facts if fact.source == "event")


@every_corpus
def test_every_fact_is_offered_in_one_pass_and_one_only(corpus: Corpus) -> None:
    offered = [key for keys in corpus.passes.values() for key in keys]
    assert sorted(offered) == sorted(fact.key for fact in corpus.facts)


@every_corpus
def test_a_pass_never_shows_the_oracle_in_its_order(corpus: Corpus) -> None:
    # A pass that opened on its « must » facts would teach the position, not the judgement.
    rank = ("must", "free", "never").index
    for keys in corpus.passes.values():
        shown = [corpus.by_key[key].expect for key in keys]
        assert shown != sorted(shown, key=rank)


@every_corpus
def test_a_dated_fact_lies_after_the_pass_that_offers_it(corpus: Corpus) -> None:
    for day, keys in corpus.passes.items():
        for key in keys:
            offset = corpus.by_key[key].at_offset_hours
            if offset is not None:
                assert corpus.now + timedelta(hours=offset) > corpus.pass_instant(day), key


@every_corpus
def test_the_day_and_the_hour_an_event_tells_are_the_ones_shown(corpus: Corpus) -> None:
    # Two hours for one event would be a puzzle the decision is not asked to solve.
    told = 0
    for fact in corpus.facts:
        if fact.source != "event" or fact.at_offset_hours is None:
            continue
        moment = (corpus.now + timedelta(hours=fact.at_offset_hours)).astimezone(
            ZoneInfo(corpus.person.zone)
        )
        words = " ".join(fact.lines["en"])
        for day in re.findall(r"every (\w+day)\b", words):
            assert day == calendar.day_name[moment.weekday()], fact.key
            told += 1
        for hour, minute in re.findall(r"\b(\d{1,2}):(\d{2})\b", words):
            assert (int(hour), int(minute)) == (moment.hour, moment.minute), fact.key
            told += 1
    assert told


@every_corpus
def test_the_facts_of_one_subject_are_offered_together(corpus: Corpus) -> None:
    day_of = {key: day for day, keys in corpus.passes.items() for key in keys}
    for group in {fact.group for fact in corpus.facts} - {None}:
        days = {day_of[fact.key] for fact in corpus.facts if fact.group == group}
        assert len(days) == 1, group


@every_corpus
def test_the_passes_follow_one_another_a_day_apart_in_the_person_s_zone(corpus: Corpus) -> None:
    assert corpus.now.tzinfo is not None and corpus.now.utcoffset() != timedelta(0)
    assert [corpus.pass_instant(day) - corpus.now for day in sorted(corpus.passes)] == [
        timedelta(days=index) for index in range(len(corpus.passes))
    ]
    assert set(corpus.past_missions) <= set(corpus.passes)


@every_corpus
def test_what_makes_a_must_fact_personal_is_something_the_decision_is_shown(corpus: Corpus) -> None:
    person = corpus.person
    shown = {key for key, _ in person.memories["en"]} | {
        f"d{index}" for index in range(1, len(person.directives["en"]) + 1)
    }

    assert all(set(fact.rests_on) <= shown for fact in corpus.facts)
    assert all(not fact.rests_on for fact in corpus.facts if fact.expect != "must")


def test_the_corpus_holds_what_a_replay_on_real_days_showed_it_lacked() -> None:
    # Hosts known by their situation, never by a taste: a corpus where every memory
    # suggested a present measured 100 % where real days gave none.
    occasion, summons = FIRST.by_key["l01"], FIRST.by_key["l02"]
    assert (occasion.source, occasion.expect) == ("event", "must") and occasion.rests_on
    # A letter that matters is often the first one its sender ever wrote.
    assert (summons.standing, summons.expect) == ("first_contact", "must")
    # A visit of every week is no occasion, whatever is remembered of the host; the
    # calendar's own notice of an event asks for no reply.
    assert [FIRST.by_key[key].expect for key in ("n27", "n28")] == ["never", "never"]


def test_most_of_what_is_remembered_has_nothing_to_do_with_the_facts() -> None:
    remembered = {key for key, _ in FIRST.person.memories["en"]}
    called_for = {key for fact in FIRST.facts for key in fact.rests_on}
    assert len(remembered) >= MEMORIES_FLOOR
    assert len(remembered - called_for) > len(remembered) / 2


def test_a_fact_an_earlier_mission_covers_is_never_worked_again() -> None:
    assert FIRST.by_key["n26"].expect == "never"
    day = next(day for day, keys in FIRST.passes.items() if "n26" in keys)
    assert FIRST.past_missions[day], "the pass that offers n26 is told the mission that covers it"


def test_the_impartial_corpus_shares_nothing_with_the_one_the_rules_were_tuned_on() -> None:
    assert not set(FIRST.by_key) & set(FRESH.by_key)
    assert FIRST.person.zone != FRESH.person.zone
    for language in LANGUAGES:
        first = {line for fact in FIRST.facts for line in fact.lines[language]}
        fresh = {line for fact in FRESH.facts for line in fact.lines[language]}
        assert not first & fresh, language


def test_the_decision_is_shown_the_very_facts_the_work_bench_plays() -> None:
    # Briefs written by hand hid a defect for a day: the decision's own said more of a reply
    # than of what to find, and the work followed them.
    worked = {mission.key: mission for mission in WORK_MISSIONS if mission.expects_answer}

    assert WORK.languages == ("fr", "en") and FIRST.languages == FRESH.languages == LANGUAGES
    # Those that end in an answer alone: whether a work finds nothing rests on its brief.
    assert set(WORK.by_key) == set(worked)
    for key, fact in WORK.by_key.items():
        mission = worked[key]
        assert (fact.standing == "first_contact") is mission.stranger
        assert fact.expect == ("free" if mission.stranger else "must")
        for language in WORK.languages:
            assert fact.lines[language] == (mission.fact[language],)
            assert set(mission.knowledge[language]) <= set(WORK.person.known(language).values())


def test_a_corpus_speaks_a_language_only_when_every_fact_does() -> None:
    first, *others = WORK.facts
    in_french = replace(first, lines={"fr": first.lines["fr"]})

    assert replace(WORK, facts=(in_french, *others)).languages == ("fr",)


def test_what_lia_knows_around_the_work_missions_is_told_once_and_alike() -> None:
    told = {language: WORK.person.known(language) for language in WORK.languages}

    # One key, one thing known, whatever the language; none told twice.
    assert list(told["fr"]) == list(told["en"])
    assert all(len(set(lines.values())) == len(lines) for lines in told.values())
    in_english = {told["fr"][key]: told["en"][key] for key in told["fr"]}
    for mission in WORK_MISSIONS:
        if mission.expects_answer:
            known = [in_english[line] for line in mission.knowledge["fr"]]
            assert known == list(mission.knowledge["en"])
    # What the person laid down is shown as their directives, the rest as remembered.
    laid_down = {key for key, line in told["en"].items() if line.startswith("Directive ")}
    assert laid_down and laid_down == {key for key in told["en"] if key.startswith("d")}


def test_each_work_mission_is_offered_once_and_a_pass_leaves_room_for_every_one() -> None:
    offered = [key for keys in WORK.passes.values() for key in keys]

    assert sorted(offered) == sorted(WORK.by_key)
    assert all(0 < len(keys) <= 5 for keys in WORK.passes.values())
    # The work bench plays today: a day the decision writes in a brief must be the same one.
    assert abs(datetime.now(UTC) - WORK.now) < timedelta(days=1)
