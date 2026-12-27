"""Unit tests for the words of the lexical road of RAG retrieval.

The tokenizer is the lexical half of RAG hybrid retrieval, and LIA indexes
user documents in all 6 supported languages. Two properties are load-bearing:

- **Latin scripts must tokenize exactly as stated here.** The tokenizer is shared
  by every space and its terms are STORED (``rag_chunks.lexemes``): a change that
  shifts French or German tokens leaves every stored passage unmatched until its
  words are written again. The one deliberate change since the words are stored:
  an apostrophe ends a word, the keyboard's as the typographic one (ADR-242
  amendment 2026-12-22, made before any instance stored a word).
- **CJK runs must not collapse into one token.** ``[\\w']+`` matches a whole
  Chinese sentence as a single word, so BM25 degenerated into exact-sentence
  matching: measured 0.062 hit@5 BM25-only on a zh corpus, against 0.487 with
  character bigrams (2026-08-22 calibration, see ADR-242).

The literals are what PostgreSQL reads (ADR-242 amendment 2026-12-21): a term
holding a quote must reach the database as the same lexeme, and a passage
without a word must become the EMPTY vector, never NULL — NULL is what the
maintenance fill selects, so a wordless passage written NULL would be selected
forever.
"""

from __future__ import annotations

import pytest

from src.core.constants import RAG_LEXICAL_QUERY_MAX_TERMS, RAG_LEXICAL_TERM_MAX_CHARS
from src.domains.rag_spaces.lexical_terms import (
    lexeme_literals,
    lexical_terms,
    query_terms,
    tokenize_text,
    tsquery_literal,
    tsvector_literal,
)


@pytest.mark.unit
class TestTokenizeTextLatin:
    """Latin-script behaviour is frozen: these are regression guards."""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (
                "Comment connecter mon agenda Google ?",
                ["comment", "connecter", "mon", "agenda", "google"],
            ),
            ("How do I add an MCP server?", ["how", "do", "add", "an", "mcp", "server"]),
            ("Wie verbinde ich meinen Kalender?", ["wie", "verbinde", "ich", "meinen", "kalender"]),
            ("¿Cómo conecto mi calendario?", ["cómo", "conecto", "mi", "calendario"]),
            ("Come collego il mio calendario?", ["come", "collego", "il", "mio", "calendario"]),
        ],
        ids=["fr", "en", "de", "es", "it"],
    )
    def test_latin_languages_tokenize_to_lowercase_words(
        self, text: str, expected: list[str]
    ) -> None:
        assert tokenize_text(text) == expected

    def test_accents_and_diacritics_are_preserved(self) -> None:
        """Accents carry meaning in 5 of the 6 locales — stripping them would
        merge distinct words (``tache``/``tâche``)."""
        assert tokenize_text("Tâche prévoyance écrite") == ["tâche", "prévoyance", "écrite"]

    def test_an_elided_article_leaves_its_noun_a_term(self) -> None:
        """A question naming ``l'URSSAF`` must meet a passage that says ``URSSAF``."""
        assert tokenize_text("Quel est le numéro de l'URSSAF ?") == [
            "quel",
            "est",
            "le",
            "numéro",
            "de",
            "urssaf",
        ]

    def test_a_possessive_leaves_its_owner_a_term(self) -> None:
        assert tokenize_text("John's invoice") == ["john", "invoice"]

    @pytest.mark.parametrize(
        "typed",
        ["L'assistant n'est pas actif", "dell'ordine 4471", "John's invoice", "aujourd'hui"],
        ids=["fr", "it", "en", "one-word"],
    )
    def test_both_apostrophes_cut_the_same_words(self, typed: str) -> None:
        """A keyboard types ``'``, a phone or a word processor writes ``’``: one question,
        one set of words, whichever wrote it."""
        assert tokenize_text(typed) == tokenize_text(typed.replace("'", "\u2019"))

    def test_trailing_apostrophe_is_not_part_of_the_token(self) -> None:
        """``users'`` must match ``users`` elsewhere in the corpus."""
        assert tokenize_text("the users' documents") == ["the", "users", "documents"]

    def test_single_character_tokens_are_dropped_as_noise(self) -> None:
        assert tokenize_text("a b to be") == ["to", "be"]

    @pytest.mark.parametrize("text", ["", "   ", "!!! ??? ...", "\n\t"])
    def test_empty_and_punctuation_only_inputs_yield_no_tokens(self, text: str) -> None:
        assert tokenize_text(text) == []

    def test_digits_are_tokens(self) -> None:
        assert tokenize_text("contrat 2026 numero AZ4471") == [
            "contrat",
            "2026",
            "numero",
            "az4471",
        ]


@pytest.mark.unit
class TestTokenizeTextCJK:
    """CJK runs are split into overlapping character bigrams."""

    def test_chinese_sentence_is_not_a_single_token(self) -> None:
        tokens = tokenize_text("如何连接我的谷歌日历")
        assert len(tokens) > 1
        assert "如何连接我的谷歌日历" not in tokens

    def test_chinese_run_becomes_overlapping_bigrams(self) -> None:
        assert tokenize_text("谷歌日历") == ["谷歌", "歌日", "日历"]

    def test_overlapping_bigrams_let_a_substring_query_match(self) -> None:
        """The point of bigrams: a query term shares tokens with the document."""
        doc = set(tokenize_text("如何连接我的谷歌日历"))
        query = set(tokenize_text("谷歌日历"))
        assert query & doc == {"谷歌", "歌日", "日历"}

    def test_mixed_cjk_and_latin_keeps_both_forms(self) -> None:
        assert tokenize_text("LIA 支持 6 种语言") == ["lia", "支持", "种语", "语言"]

    def test_isolated_cjk_character_is_kept_whole(self) -> None:
        """A one-character run has no bigram; dropping it would lose the term."""
        assert tokenize_text("中 文") == ["中", "文"]

    def test_punctuation_separates_cjk_runs(self) -> None:
        assert tokenize_text("日历，提醒") == ["日历", "提醒"]

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("カレンダー", ["カレ", "レン", "ンダ", "ダー"]),
            ("일정", ["일정"]),
        ],
        ids=["japanese-katakana", "korean-hangul"],
    )
    def test_other_cjk_scripts_are_covered(self, text: str, expected: list[str]) -> None:
        assert tokenize_text(text) == expected


@pytest.mark.unit
class TestTokenizeTextProperties:
    """Invariants that must hold whatever the script."""

    @pytest.mark.parametrize(
        "text",
        [
            "Comment connecter mon agenda ?",
            "如何连接我的谷歌日历",
            "LIA 支持 6 种语言",
            "L'assistant n'est pas actif",
        ],
    )
    def test_tokenization_is_deterministic(self, text: str) -> None:
        assert tokenize_text(text) == tokenize_text(text)

    @pytest.mark.parametrize(
        "text",
        [
            "Comment CONNECTER mon Agenda ?",
            "如何连接",
            "MiXeD CaSe 语言",
        ],
    )
    def test_output_is_always_lowercase(self, text: str) -> None:
        assert all(t == t.lower() for t in tokenize_text(text))


@pytest.mark.unit
class TestLexicalTerms:
    """The terms a passage or a question is indexed and searched by."""

    def test_terms_are_distinct_sorted_and_lowercased(self) -> None:
        assert lexical_terms("Le contrat, le CONTRAT et l'avenant") == (
            "avenant",
            "contrat",
            "et",
            "le",
        )

    def test_a_term_longer_than_the_bound_is_left_out(self) -> None:
        """A run of word characters past the bound is an encoded blob nobody types."""
        kept, dropped = "a" * RAG_LEXICAL_TERM_MAX_CHARS, "b" * (RAG_LEXICAL_TERM_MAX_CHARS + 1)
        assert lexical_terms(f"{kept} {dropped}") == (kept,)

    def test_a_text_without_a_word_has_no_term(self) -> None:
        assert lexical_terms("?! … 1") == ()


@pytest.mark.unit
class TestQueryTerms:
    """A question is searched by its terms; a pasted page by its longest ones."""

    def test_a_question_keeps_every_term(self) -> None:
        assert query_terms("Le contrat AZ4471, le contrat") == ("az4471", "contrat", "le")

    def test_a_pasted_page_keeps_only_its_longest_terms(self) -> None:
        """Each term costs one count in the database: a pasted page must not cost hundreds."""
        filler = " ".join(f"w{index:03d}" for index in range(RAG_LEXICAL_QUERY_MAX_TERMS * 3))
        terms = query_terms(f"{filler} extraordinarily specific")
        assert len(terms) == RAG_LEXICAL_QUERY_MAX_TERMS
        assert {"extraordinarily", "specific"} <= set(terms)
        assert list(terms) == sorted(terms)

    def test_equal_lengths_are_chosen_in_code_point_order(self) -> None:
        filler = [f"w{index:03d}" for index in range(RAG_LEXICAL_QUERY_MAX_TERMS + 5)]
        assert query_terms(" ".join(reversed(filler))) == tuple(
            filler[:RAG_LEXICAL_QUERY_MAX_TERMS]
        )


@pytest.mark.unit
class TestLiterals:
    """The text forms PostgreSQL's ``tsvector`` and ``tsquery`` inputs read."""

    def test_tsvector_literal_quotes_each_term(self) -> None:
        assert tsvector_literal(["l'avenant", "contrat", "contrat"]) == "'contrat' 'l''avenant'"
        assert tsvector_literal(["a\\b"]) == "'a\\\\b'"

    def test_tsvector_literal_of_nothing_is_the_empty_vector(self) -> None:
        assert tsvector_literal([]) == ""

    def test_tsquery_literal_is_an_alternative_of_quoted_terms(self) -> None:
        assert tsquery_literal(["l'avenant", "contrat"]) == "'contrat' | 'l''avenant'"

    def test_tsquery_literal_refuses_no_term(self) -> None:
        with pytest.raises(ValueError):
            tsquery_literal([])

    def test_each_text_gets_its_literal_and_a_wordless_one_the_empty_vector(self) -> None:
        assert lexeme_literals(["Le contrat", "?!", "谷歌日历"]) == [
            "'contrat' 'le'",
            "",
            "'日历' '歌日' '谷歌'",
        ]
