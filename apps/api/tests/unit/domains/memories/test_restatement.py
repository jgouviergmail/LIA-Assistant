"""One memory restates another only when it says all of its words, in their order (ADR-405).

Nearness in meaning is not sameness: two allergies, two weekends or two births stand as
near one another as two wordings of one fact. What a merge may retire is therefore read
from the words, in every language, and the doubt keeps both memories.
"""

from __future__ import annotations

import pytest

from src.domains.memories.restatement import restates

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "other"),
    [
        ("I live in Lyon", "i live in Lyon."),
        ("I live in Lyon with my sister", "I live in Lyon"),
        ("I have been allergic to peanuts since childhood", "I have been allergic to peanuts"),
        ("Je suis allergique aux arachides depuis l’enfance", "je suis allergique aux arachides !"),
        ("J’habite l’Isère", "J'habite l'Isère"),
        ("Ich wohne seit 2019 in Köln", "Ich wohne in Köln"),
        ("Vivo en Sevilla con mis padres", "Vivo en Sevilla"),
        ("Abito a Torino, vicino al parco", "Abito a Torino"),
        ("我现在住在里昂", "我住在里昂。"),
        # A denial that came later says every word it denies.
        ("Non bevo caffè", "Bevo caffè"),
    ],
)
def test_the_same_words_with_others_added_say_everything(text: str, other: str) -> None:
    assert restates(text, other) is True


def test_a_text_that_says_less_does_not() -> None:
    assert restates("I live in Lyon", "I live in Lyon with my sister") is False


@pytest.mark.parametrize(
    ("one", "other"),
    [
        # One word tells two facts apart.
        ("I am allergic to peanuts", "I am allergic to pollen"),
        ("J'adore la cuisine japonaise", "J'adore la cuisine italienne"),
        ("我喜欢日本菜", "我喜欢意大利菜"),
        # So does a date, a number, a sign or a single letter.
        ("Week-end à Lyon en mars 2027", "Week-end à Lyon en mai 2027"),
        ("New Year's Eve 2026 at the mountain hut", "New Year's Eve 2027 at the mountain hut"),
        ("My blood type is A", "My blood type is B"),
        ("Ma correction est de -3", "Ma correction est de +3"),
        ("Er zahlt 10 €", "Er zahlt 10 %"),
        # The same words in another order are another fact.
        ("Paul is taller than Luke", "Luke is taller than Paul"),
        ("他比我高", "我比他高"),
        # An accent can be the word.
        ("Mon oncle est pêcheur", "Mon oncle est pécheur"),
        # What a plan became is not the plan.
        ("I am taking my driving test in December", "I have had my licence since December"),
    ],
)
def test_two_facts_that_read_alike_are_told_apart(one: str, other: str) -> None:
    assert (restates(one, other), restates(other, one)) == (False, False)
