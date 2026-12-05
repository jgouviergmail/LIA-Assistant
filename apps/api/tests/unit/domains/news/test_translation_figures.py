"""A translation keeps the value of every figure, written as its own language writes it.

Measured in production on 2026-12-04: of 88 title translations paid for and then refused, every
one held a figure, and half an English thousands separator (« 10,000 »), against 0.2 % of the
accepted ones: the model wrote « 10 000 » and « 1,5 », as French does, and the rule compared
spellings. The rule now compares values, and still refuses a value that changed.
"""

from time import perf_counter

import pytest

from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.translation.planning import plan_translation
from src.domains.news.translation.schemas import (
    TranslatedBlock,
    TranslatedUnit,
    TranslationUnitSpec,
)
from src.domains.news.translation.validation import (
    NewsTranslationRefused,
    figures,
    same_figures,
    validate_unit,
)
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

#: The two spaces French typography puts in a figure, written by their code points.
NO_BREAK = chr(0x00A0)
NARROW = chr(0x202F)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.5", [{("1", "5")}]),
        ("1,5", [{("1", "5")}]),
        ("10,000", [{("10000", ""), ("10", "")}]),
        ("10 000", [{("10000", "")}]),
        ("10" + NARROW + "000", [{("10000", "")}]),
        ("10" + NO_BREAK + "000", [{("10000", "")}]),
        ("1'000'000", [{("1000000", "")}]),
        ("1.234.567", [{("1234567", "")}]),
        ("1.234,5", [{("1234", "5")}]),
        ("1,234.56", [{("1234", "56")}]),
        ("0.50", [{("0", "5")}]),
        ("04", [{("4", "")}]),
        ("１２", [{("12", "")}]),
        ("GPT-4.5", [{("4", "5")}]),
        ("2020-2021", [{("2020", "")}, {("2021", "")}]),
        ("12/04/2026", [{("12", "")}, {("4", "")}, {("2026", "")}]),
        ("10:30", [{("10", "")}, {("30", "")}]),
        ("2025, 2026", [{("2025", "")}, {("2026", "")}]),
        ("Top 10 2026", [{("10", "")}, {("2026", "")}]),
        # Spaces group thousands only after one to three digits, never after a decimal.
        ("2020 150", [{("2020", "")}, {("150", "")}]),
        ("99.5 100.5", [{("99", "5")}, {("100", "5")}]),
        ("1 2345", [{("1", "")}, {("2345", "")}]),
        ("10 000,5", [{("10000", "5")}]),
        ("no figure", []),
    ],
)
def test_a_figure_is_read_as_the_values_it_may_stand_for(
    text: str, expected: list[set[tuple[str, str]]]
) -> None:
    assert figures(text) == [frozenset(readings) for readings in expected]


@pytest.mark.parametrize(
    ("source", "translation"),
    [
        ("10,000 units, up 1.5%", "10 000 unités, en hausse de 1,5 %"),
        ("10,000 units, up 1.5%", f"10{NARROW}000 unités, en hausse de 1,5{NARROW}%"),
        ("10,000 units, up 1.5%", "10.000 Einheiten, ein Plus von 1,5 %"),
        ("1,500 jobs", "1500 emplois"),
        ("$2.5bn", "2,5 milliards de dollars"),
        ("on 12/04/2026", "le 04/12/2026"),
        ("from 2020-2021", "de 2020 à 2021"),
        ("GPT-4.5", "GPT-4,5"),
        ("0.50%", "0,5 %"),
        ("1 234,5", "1,234.5"),
    ],
)
def test_a_value_written_as_another_language_writes_it_is_the_same_figure(
    source: str, translation: str
) -> None:
    assert same_figures(source, translation)


@pytest.mark.parametrize(
    ("source", "translation"),
    [
        ("up 1.5%", "en hausse de 15 %"),
        ("0.5 point", "5 points"),
        ("10,000 units", "100 000 unités"),
        ("10,000 units", "des milliers d'unités"),
        ("in 2026", "en 2025"),
        ("5 and 7", "5 et 5"),
        ("one", "1"),
    ],
)
def test_a_figure_whose_value_changed_or_vanished_is_refused(source: str, translation: str) -> None:
    assert not same_figures(source, translation)


def _spec(text: str, language: str) -> TranslationUnitSpec:
    config = get_llm_config_for_agent(settings, "news_translation")
    unit = plan_translation(
        (NewsBlock("x", "paragraph", text),),
        language=language,
        config=config,
        context_tokens=config.max_tokens + 16_000,
    ).units[0]
    assert unit.translation is not None
    return unit.translation


@pytest.mark.parametrize(
    ("source", "language", "translation"),
    [
        (
            "The company sold 10,000 phones last year, up 1.5% on the year before.",
            "fr",
            "La société a vendu 10 000 téléphones l'an dernier, soit 1,5 % de plus que l'année précédente.",
        ),
        (
            "The company sold 10,000 phones last year, up 1.5% on the year before.",
            "de",
            "Das Unternehmen verkaufte im vergangenen Jahr 10.000 Telefone, 1,5 % mehr als im Jahr davor.",
        ),
    ],
)
async def test_a_paid_translation_writing_its_own_figures_is_admitted(
    source: str, language: str, translation: str
) -> None:
    spec = _spec(source, language)
    answer = TranslatedUnit(
        language=language, blocks=[TranslatedBlock(id=spec.spans[0].id, text=translation)]
    )

    assert await validate_unit(spec, answer) == answer.model_dump_json()


async def test_a_refusal_names_its_rule_for_the_logs() -> None:
    spec = _spec("The company sold 10,000 phones last year, up 1.5% on the year before.", "fr")
    answer = TranslatedUnit(
        language="fr",
        blocks=[
            TranslatedBlock(
                id=spec.spans[0].id,
                text="La société a vendu 10 000 téléphones l'an dernier, soit 15 % de plus.",
            )
        ],
    )

    with pytest.raises(NewsTranslationRefused) as refused:
        await validate_unit(spec, answer)
    assert refused.value.code == "news_translation_numbers"
    # A refusal is still a ValueError: publication reads it as one.
    assert isinstance(refused.value, ValueError)


def test_a_long_text_full_of_figures_pairs_them_without_recursion_or_delay() -> None:
    """A whole article's chunk may hold hundreds of figures, reordered by the translation.

    The pairing is breadth first, without recursion: a recursive one could exceed the
    interpreter's depth on such a chunk, and publication only reads a refusal as a
    ValueError, so the translation would have waited for ever.
    """
    count = 1_000
    source = "; ".join(f"{index}.5" for index in range(count))
    translation = "; ".join(f"{index},5" for index in reversed(range(count)))

    started = perf_counter()
    assert same_figures(source, translation)
    assert not same_figures(source, translation.replace("999,5", "999,6"))
    assert perf_counter() - started < 2.0
