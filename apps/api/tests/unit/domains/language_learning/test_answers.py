"""One way to read a typed answer, shared with the browser through the same test vectors."""

from typing import TypedDict

import pytest
from pydantic import TypeAdapter

from src.core.training import PracticeLanguage
from src.domains.language_learning.answers import RATING_OF, Grade, grade, holds_term, normalize
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


class AnswerVector(TypedDict):
    """The shared grading contract, validated before either oracle is run."""

    language: PracticeLanguage
    expected: list[str]
    given: str
    grade: Grade


VECTORS = TypeAdapter(list[AnswerVector]).validate_json(
    (
        repo_root_or_skip()
        / "apps"
        / "web"
        / "src"
        / "lib"
        / "language-quarter"
        / "__tests__"
        / "answer-vectors.json"
    ).read_text(encoding="utf-8")
)


@pytest.mark.parametrize(
    "vector", VECTORS, ids=[f"{v['language']}:{v['given']!r}" for v in VECTORS]
)
def test_the_server_grades_like_the_browser(vector: AnswerVector) -> None:
    assert grade(vector["expected"], vector["given"], vector["language"]) == vector["grade"]


def test_a_grade_maps_to_one_scheduler_rating() -> None:
    assert RATING_OF == {"exact": 3, "close": 2, "typo": 2, "wrong": 1}


def test_normalising_keeps_meaning_and_drops_only_form() -> None:
    assert normalize("  « Bonjour ! »  ") == "bonjour"
    assert normalize("I’m  here") == "i'm here"
    assert normalize("Straße") == "straße"


@pytest.mark.parametrize(
    "language,term,quote",
    [
        ("it", "il binario", "Da quale Binario parte?"),
        ("it", "il binario", "la binario"),
        ("it", "cambiare", "Vorrei cambio il biglietto"),
        ("it", "vorrei cambiare", "Vorrei cambiare il posto"),
        ("it", "l'orario", "Qual è l’orario?"),
        ("fr", "le supplément", "il y a un supplement ?"),
        ("en", "to change", "I changed my ticket"),
        ("de", "der Fahrschein", "Zwei Fahrscheine bitte"),
        ("es", "el andén", "¿En qué andén?"),
        ("zh-CN", "站台", "请问在哪个站台？"),
    ],
)
def test_a_quote_uses_a_term_whatever_its_article_or_inflection(
    language: str, term: str, quote: str
) -> None:
    assert holds_term(quote, term, language)


@pytest.mark.parametrize(
    "language,term,quote",
    [
        ("it", "il binario", "il treno parte"),
        ("it", "vorrei cambiare", "Vorrei un caffè"),
        ("it", "pane", "panino"),
        ("it", "cambiare", "Il cambiamento va bene"),
        ("en", "under", "I have an understanding"),
        ("de", "der Fahrschein", "Wo ist der Fahrscheinautomat?"),
        ("de", "der Zug", "der Bus kommt"),
        ("zh-CN", "站台", "车站"),
    ],
)
def test_a_quote_without_the_terms_own_words_does_not_use_it(
    language: str, term: str, quote: str
) -> None:
    assert not holds_term(quote, term, language)
