"""How a device's name for a discussion meets the name the person gave it."""

import pytest

from src.domains.external_access.discussions import normalize_discussion_title

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("Maison", "maison"),
        ("  Maison   bleue ", "maison bleue"),
        ("ＭＡＩＳＯＮ", "maison"),
        ("Straße", "STRASSE"),
        ("maison\tbleue", "Maison Bleue"),
    ],
)
def test_case_width_and_spacing_never_matter(typed: str, stored: str) -> None:
    assert normalize_discussion_title(typed) == normalize_discussion_title(stored)


@pytest.mark.parametrize(
    ("one", "other"), [("Été", "Ete"), ("Noël", "Noel"), ("maison", "maisons")]
)
def test_accents_and_letters_keep_names_apart(one: str, other: str) -> None:
    assert normalize_discussion_title(one) != normalize_discussion_title(other)
