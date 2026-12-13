"""One text names a place, the same for every entity that has one (ADR-335 amendment).

Owner directive (2026-12-06): a free entry naming a correct city must resolve, and a
place written into the person's data keeps the words that name it. Measured on the real
geocoder before choosing the form: a name before an address moved no result (0 m on
four addresses, 13 m for a museum, its own point).
"""

import pytest

from src.core.place_text import names_no_place, place_text

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("name", "address", "text"),
    [
        # A name the address does not hold comes first: a person reads it, a geocoder too.
        (
            "Musée des Confluences",
            "86 Quai Perrache, 69002 Lyon, France",
            "Musée des Confluences, 86 Quai Perrache, 69002 Lyon, France",
        ),
        ("Salle Horizon", "3 Place Bellecour", "Salle Horizon, 3 Place Bellecour"),
        # A name the address already holds, or one holding the address, is said once.
        ("12 rue de Metz, Nancy", "12 rue de Metz, Nancy", "12 rue de Metz, Nancy"),
        ("rue de metz", "12 Rue de Metz, Nancy", "12 Rue de Metz, Nancy"),
        (
            "Brasserie Georges, 30 Cours de Verdun, Lyon",
            "30 Cours de Verdun, Lyon",
            "Brasserie Georges, 30 Cours de Verdun, Lyon",
        ),
        # One of the two alone.
        ("Room 2", None, "Room 2"),
        (None, "3 Place Bellecour", "3 Place Bellecour"),
        ("", "3 Place Bellecour", "3 Place Bellecour"),
        # Lines a calendar or an address book wrote are joined into one text.
        (
            "Brasserie Georges\n30 Cours de Verdun\r\n\n69002 Lyon",
            None,
            "Brasserie Georges, 30 Cours de Verdun, 69002 Lyon",
        ),
        ("  Room 2  ", "  ", "Room 2"),
        # A link names a meeting, never a place: the address stands alone.
        ("https://meet.example.invalid/abc", "3 Place Bellecour", "3 Place Bellecour"),
    ],
)
def test_a_place_is_its_name_then_its_address(name: object, address: object, text: str) -> None:
    assert place_text(name, address) == text


@pytest.mark.parametrize(
    ("name", "address"),
    [
        ("https://meet.example.invalid/abc", None),
        ("Room 2 - https://meet.example.invalid/abc", ""),
        ("Room\x002", None),
        (" \n ", None),
        (7, None),
        (None, None),
        ("", ""),
    ],
)
def test_a_link_or_nothing_names_no_place(name: object, address: object) -> None:
    assert place_text(name, address) is None


@pytest.mark.parametrize(
    ("text", "no_place"),
    [("https://x.invalid", True), ("a\x00b", True), ("3 Place Bellecour", False), ("", False)],
)
def test_one_rule_says_which_text_names_no_place(text: str, no_place: bool) -> None:
    assert names_no_place(text) is no_place
