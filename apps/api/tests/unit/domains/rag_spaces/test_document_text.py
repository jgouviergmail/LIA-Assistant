"""A space document is read whole from its passages, each overlap removed (owner request 2026-11-26).

The passages the search reads overlap (``rag_spaces_chunk_overlap``); laid back in their order,
each overlap with the previous one removed, they give the text they were cut from, for every
document already indexed: the PV of 2026-11-26 holds its resolution 11-4 there.
"""

from __future__ import annotations

import pytest

from src.domains.rag_spaces.document_text import joined_passages
from src.domains.rag_spaces.processing import _split_into_passages

pytestmark = pytest.mark.unit


def _minutes() -> str:
    resolutions = [
        f"Résolution 11-{index} : l'assemblée générale, après en avoir délibéré, adopte "
        f"le calendrier des appels de fonds travaux numéro {index} à la majorité de "
        "l'article 24, les copropriétaires présents ou représentés ayant voté."
        for index in range(1, 60)
    ]
    return "Procès-verbal de l'assemblée générale 2017\n\n" + "\n\n".join(resolutions)


def test_the_indexed_passages_give_back_the_text_they_were_cut_from() -> None:
    text = _minutes()
    passages = _split_into_passages(text)
    assert len(passages) > 5

    joined = joined_passages(passages)

    assert joined.split() == text.split()
    assert "Résolution 11-59" in joined and joined.rstrip().endswith("ayant voté.")


def test_no_overlap_between_two_passages_is_joined_by_a_line() -> None:
    assert joined_passages(["Premier paragraphe entier.", "Second paragraphe entier."]) == (
        "Premier paragraphe entier.\nSecond paragraphe entier."
    )


def test_a_passage_wholly_repeated_by_the_next_adds_nothing_twice() -> None:
    first = "Le syndic présente les comptes de l'exercice 2016."
    second = "présente les comptes de l'exercice 2016. Ils sont approuvés."
    assert joined_passages([first, second]) == (
        "Le syndic présente les comptes de l'exercice 2016. Ils sont approuvés."
    )


def test_a_short_coincidence_is_no_overlap() -> None:
    # « de » ends one passage and starts the next: shorter than an anchor, no merge.
    assert joined_passages(["Le procès-verbal de", "de la séance."]) == (
        "Le procès-verbal de\nde la séance."
    )


def test_nothing_and_one_passage() -> None:
    assert joined_passages([]) == ""
    assert joined_passages(["Seul."]) == "Seul."
