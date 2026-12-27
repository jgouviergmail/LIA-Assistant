"""The measuring bench tells which of the six languages a short memory is written in."""

from __future__ import annotations

import re

import pytest

from scripts.memories import admission_corpus as corpus
from scripts.memories.content_language import language_of

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Je me fais opérer du genou le 14 janvier 2027", "fr"),
        ("J’ai obtenu mon permis", "fr"),
        ("I am training for a marathon in April 2027", "en"),
        ("Ich verbringe den Sommer 2027 mit meiner Schwester", "de"),
        ("Estoy esperando los resultados de mis pruebas", "es"),
        ("Sto organizzando la festa di mia sorella per marzo 2027", "it"),
        ("我正在装修新房，预计2027年3月底完工", "zh"),
        # Neighbours that share their small words: « son » is French and Spanish.
        ("Noé passe son brevet de natation en mars.", "fr"),
        ("Al final la mudanza a Valencia se retrasa a mayo.", "es"),
        ("Soy profesor de química en un instituto.", "es"),
        ("Sto scrivendo un romanzo, vorrei finirlo entro l'estate.", "it"),
        ("I swim every morning before work.", "en"),
        # A standing instruction speaks to somebody.
        ("Bitte keine Witze mehr in deinen Antworten.", "de"),
        ("De ahora en adelante llámame Leo.", "es"),
        ("D'ora in poi, rivolgiti a me usando il «lei».", "it"),
        ("Always cite your sources when you talk about health.", "en"),
        # Nothing to tell by: a name and a date read the same everywhere.
        ("Lisbonne 2027", None),
        ("", None),
    ],
)
def test_a_short_sentence_is_read_in_its_language(text: str, language: str | None) -> None:
    assert language_of(text) == language


def test_every_sentence_of_the_corpus_long_enough_is_read() -> None:
    """A language the reader cannot tell is a check that says nothing of that scenario."""
    rows = [*corpus.MEMORY_SCENARIOS, *corpus.MEMORY_HOLDOUT, *corpus.MEMORY_FRESH]
    unread = [
        row.id
        for row in rows
        if row.expect_create and re.search(r"\w", row.turns[-1][1]) and not _read(row.turns[-1][1])
    ]

    assert unread == []


def _read(text: str) -> bool:
    return language_of(text) is not None
