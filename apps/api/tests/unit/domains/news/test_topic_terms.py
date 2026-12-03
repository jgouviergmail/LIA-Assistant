"""A topic term matches where a word starts: a subject gathers what it names, and only that."""

import re

import pytest

from src.core.constants import NEWS_TOPIC_WHOLE_WORD_MAX_CHARS
from src.domains.news.search import news_search_text
from src.domains.news.topic_terms import term_matches, term_pattern

pytestmark = pytest.mark.unit


def matches(term: str, sentence: str) -> bool:
    """Match against a sentence prepared as the feed prepares a title and its preview."""
    return term_matches(term, news_search_text(sentence))


@pytest.mark.parametrize(
    ("term", "sentence"),
    [
        # The defect this rule ends: a plain substring found these.
        ("IA", "Les médias sociaux face à une initiative européenne"),
        ("eau", "Un nouveau bureau pour le tableau de bord"),
        ("or", "L'organisation revoit son ordre du jour"),
        ("UE", "La banque évoque une conséquence durable"),
        ("art", "Le départ du quartier et la carte des partis"),
    ],
)
def test_a_term_never_matches_inside_a_word(term: str, sentence: str) -> None:
    assert not matches(term, sentence)


@pytest.mark.parametrize(
    ("term", "sentence"),
    [
        ("IA", "L'IA générative, nouvel enjeu"),
        ("ia", "Que change l’IA ?"),
        ("eau", "Le prix de l'eau augmente"),
        ("UE", "L'UE adopte le texte (UE, Conseil)"),
        ("or", "Le cours de l'or atteint un record"),
    ],
)
def test_a_short_term_matches_its_whole_word_whatever_surrounds_it(
    term: str, sentence: str
) -> None:
    assert len(news_search_text(term)) <= NEWS_TOPIC_WHOLE_WORD_MAX_CHARS
    assert matches(term, sentence)


@pytest.mark.parametrize(
    ("term", "sentence", "found"),
    [
        # A longer term matches a word's start: its plural and its inflections follow.
        ("élection", "Les élections européennes approchent", True),
        ("Élection", "une election partielle", True),
        ("banque", "Les banques centrales temporisent", True),
        ("énergie", "La transition énergétique", False),
        ("nucléaire", "L'énergie nucléaire revient", True),
        # Never the end or the middle of another word.
        ("élection", "La réélection du maire", False),
        ("port", "Un rapport sur le transport et l'aéroport", False),
        ("port", "Le port de Marseille et ses portiques", True),
    ],
)
def test_a_longer_term_matches_where_a_word_starts(term: str, sentence: str, found: bool) -> None:
    assert matches(term, sentence) is found


def test_an_expression_is_matched_as_written_from_a_word_start() -> None:
    assert matches("banque centrale", "La Banque centrale européenne maintient ses taux")
    assert matches("Banque  Centrale", "la banque centrale")
    assert not matches("banque centrale", "La banque et la centrale d'achat")
    assert not matches("que centrale", "La banque centrale")


@pytest.mark.parametrize(
    ("term", "sentence", "found"),
    [
        # An edge that is not a letter or a digit is matched as written.
        ("C++", "Un compilateur C++ plus rapide", True),
        ("C++", "La vitamine C et le calcium", False),
        (".NET", "La plateforme .NET évolue", True),
        ("5G", "Le déploiement de la 5G", True),
        ("5G", "Un forfait 15Go", False),
        # A regular-expression character in a term is a character, never a rule.
        ("a.b", "le fichier a.b", True),
        ("a.b", "le fichier axb", False),
        ("(test", "un (test) simple", True),
    ],
)
def test_punctuation_and_digits_are_matched_literally(
    term: str, sentence: str, found: bool
) -> None:
    assert matches(term, sentence) is found


def test_a_text_without_word_spaces_keeps_the_plain_substring() -> None:
    # Chinese has no word edge to anchor on: a term is found wherever it is written.
    assert matches("能源", "欧盟公布新的能源政策")
    assert matches("新能源", "欧盟公布新能源汽车政策")
    assert term_pattern("能源") == "能源"


@pytest.mark.parametrize(
    ("term", "sentence", "found"),
    [
        # An unspaced character is an edge for the word written beside it.
        ("AI", "生成式AI的新进展", True),
        ("GDP", "中国GDP增长5%", True),
        ("iPhone", "苹果发布iPhone新机型", True),
        ("AI", "生成式PAID的新进展", False),
        ("AI", "生成式AIGC的新进展", False),
        # A longer word still matches from its start only.
        ("phone", "苹果发布iPhone新机型", False),
    ],
)
def test_a_word_written_inside_an_unspaced_text_is_still_a_word(
    term: str, sentence: str, found: bool
) -> None:
    assert matches(term, sentence) is found


@pytest.mark.parametrize(
    "term", ["IA", "élection", "banque centrale", "C++", ".NET", "能源", "a.b"]
)
def test_a_pattern_always_holds_its_term_literally(term: str) -> None:
    # The SQL filter narrows on the literal substring before it tries the pattern: that is
    # only sound while a match of the pattern holds the normalized term as written.
    needle = news_search_text(term)
    text = f"avant {needle} apres"
    assert term_matches(term, text) and needle in text
    assert re.fullmatch(term_pattern(term), needle) is not None


def test_a_term_with_no_word_is_refused() -> None:
    with pytest.raises(ValueError, match="news_topic_term_empty"):
        term_pattern("   ")


def test_the_pattern_is_the_single_spelling_both_engines_read() -> None:
    # Lookarounds and escapes only: no word-boundary escape, which each engine spells its
    # own way (`\b` in Python, `\y`, `\m` and `\M` in PostgreSQL).
    for term in ("IA", "élection", "banque centrale", "C++", "a.b"):
        pattern = term_pattern(term)
        assert not re.search(r"\\[bymM]", pattern)
