"""The end-to-end bench reads a fact by a pattern: what it counts as « stated » is pinned here.

``measure_engine_choice_turns`` compares what the pipeline and the loop answer; its verdict
rests on ``facts_stated`` and ``listed_beyond``, so a hollow answer must not pass, markup or
accents must not hide a fact, and what a limited request expects must be what the seeded
data really holds (ADR-390 amendment 2026-12-15).
"""

from __future__ import annotations

import re

import pytest

from scripts.agents.execution_mode_corpus import SEED_REMINDERS, SEED_TICKETS
from scripts.agents.measure_engine_choice_turns import (
    REQUESTS,
    Request,
    _folded,
    facts_stated,
    listed_beyond,
)

pytestmark = pytest.mark.unit


def _request(fragment: str) -> Request:
    return next(request for request in REQUESTS if fragment in request.prompt)


def _matching(patterns: tuple[str, ...], seeds: list[str]) -> set[str]:
    return {seed for seed in seeds for pattern in patterns if re.search(pattern, _folded(seed))}


def test_a_fact_is_read_through_markup_accents_and_case() -> None:
    answer = (
        "<p>Hélène Garnier est la <strong>Présidente</strong> de l'association des PARENTS.</p>"
    )
    assert facts_stated(answer, (("presidente", 1), ("parents", 1))) == [True, True]


def test_a_fact_asked_three_times_is_not_met_by_one_mention() -> None:
    temperature = _request("3 prochains jours").facts
    assert facts_stated("Demain : 12 °C.", temperature) == [False]
    assert facts_stated("Lundi 12 °C, mardi 9 °C, mercredi 14 degrés.", temperature) == [True]


def test_an_answer_that_states_nothing_states_no_fact() -> None:
    assert facts_stated("Je n'ai rien trouvé à ce sujet.", (("capitaine", 1), ("voile", 1))) == [
        False,
        False,
    ]


def test_a_limit_is_read_on_what_the_answer_lists() -> None:
    """Measured 2026-12-15: two rows listed, then « the two others come afterwards »."""
    beyond = _request("2 prochains rappels").beyond
    rows = "<li>Appeler le garagiste</li><li>Rapporter les livres à la médiathèque</li>"
    afterwards = "<p>Le dossier de subvention et la cotisation viennent ensuite.</p>"

    assert listed_beyond(f"{afterwards}<ul>{rows}</ul>", beyond) == []
    assert listed_beyond(f"<ul>{rows}<li>Envoyer le dossier de subvention</li></ul>", beyond) == [
        "subvention"
    ]


def test_an_answer_that_lists_nothing_is_read_whole() -> None:
    beyond = _request("2 prochains rappels").beyond
    prose = "Le garagiste, la médiathèque, puis le dossier de subvention."

    assert listed_beyond("Le garagiste demain, puis la médiathèque.", beyond) == []
    assert listed_beyond(prose, beyond) == ["subvention"]


def test_the_reminders_expected_are_the_two_nearest_the_seed_holds() -> None:
    """The oracle follows the seed: moving a seeded reminder must move what is expected."""
    request = _request("2 prochains rappels")
    nearest = [content for content, _offset, _wall in sorted(SEED_REMINDERS, key=lambda r: r[1])]
    facts = tuple(pattern for pattern, _times in request.facts)

    assert _matching(facts, nearest) == set(nearest[:2])
    assert _matching(request.beyond, nearest) == set(nearest[2:])


def test_the_tickets_expected_are_the_two_nearest_due_the_seed_holds() -> None:
    request = _request("2 tickets")
    dated = sorted((due, title) for title, _d, _p, _s, due in SEED_TICKETS if due is not None)
    undated = [title for title, _d, _p, _s, due in SEED_TICKETS if due is None]
    titles = [title for _due, title in dated] + undated
    facts = tuple(pattern for pattern, _times in request.facts)

    assert _matching(facts, titles) == {title for _due, title in dated[:2]}
    assert _matching(request.beyond, titles) == set(titles[2:])
