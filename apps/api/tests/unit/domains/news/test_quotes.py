"""A quotation is found under typography alone, and kept as its source spells it."""

import pytest

from src.domains.news.ai.quotes import locate_quote

pytestmark = pytest.mark.unit

# A French sentence as a publisher sets it: typographic apostrophe, non-breaking spaces
# before the colon and inside the guillemets, a narrow one before the question mark.
SOURCE = (
    "L’inflation a ralenti : elle s’établit à 2,1 % en novembre, "
    "« un plus bas depuis trois ans », selon l’institut.\n"
    "Faut-il s’en réjouir ?"
)


def test_a_verbatim_quotation_is_returned_as_typed() -> None:
    quote = "elle s’établit à 2,1 % en novembre"
    assert locate_quote(SOURCE, quote) == quote


@pytest.mark.parametrize(
    "typed,literal",
    [
        # A straight apostrophe and ordinary spaces, as a model retypes them.
        (
            "L'inflation a ralenti : elle s'établit à 2,1 % en novembre",
            "L’inflation a ralenti : elle s’établit à 2,1 % en novembre",
        ),
        # A line break read as one space, and the narrow space before the question mark.
        (
            "selon l'institut. Faut-il s'en réjouir ?",
            "selon l’institut.\nFaut-il s’en réjouir ?",
        ),
        # Spaces around the quotation are not part of it.
        ("  un plus bas depuis trois ans  ", "un plus bas depuis trois ans"),
    ],
)
def test_a_quotation_retyped_in_plain_typography_is_given_back_as_the_source_spells_it(
    typed: str, literal: str
) -> None:
    assert locate_quote(SOURCE, typed) == literal
    assert literal in SOURCE


@pytest.mark.parametrize(
    "typed",
    [
        "elle s'établit à 2,7 % en novembre",  # another figure
        "elle s'etablit a 2,1 % en novembre",  # accents dropped: other words
        "L'INFLATION A RALENTI",  # another case
        "un plus haut depuis trois ans",  # another word
        "   ",
        "",
    ],
)
def test_other_words_are_never_the_passage(typed: str) -> None:
    assert locate_quote(SOURCE, typed) is None


def test_a_run_of_spaces_in_the_source_is_one_space_of_the_quotation() -> None:
    source = "Le texte\n\n  sera examiné\tla semaine prochaine."
    assert locate_quote(source, "Le texte sera examiné la semaine") == (
        "Le texte\n\n  sera examiné\tla semaine"
    )
