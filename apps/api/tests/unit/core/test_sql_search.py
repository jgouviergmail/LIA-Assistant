"""A search term is a NEEDLE, never a pattern (ADR-276 cold review).

``LIKE``'s two wildcards are ordinary characters to whoever types them: ``_``
is what a person writes in a snake_case title, ``%`` what they write in a rate.
Measured on a real PostgreSQL server, unescaped: ``_`` matched EVERY title on
the board, and ``100%`` matched « Budget 1000 euros ». The conversation search
has escaped them since it was written (``message_reads.matching_content``); the
board did not, and both now go through this one helper.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import ClauseElement, String, column
from sqlalchemy.dialects import postgresql

from src.core.sql_search import (
    LIKE_ESCAPE,
    containing,
    containing_every_word,
    escape_like,
    first_position,
    search_words,
)
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

_CONTENT = column("content", String)
_TITLE = column("title", String)


def _compiled(expression: ClauseElement) -> str:
    """An expression as PostgreSQL is sent it, its parameters left as placeholders."""
    return str(expression.compile(dialect=postgresql.dialect()))


class TestEscapeLike:
    def test_a_wildcard_becomes_the_character_it_looks_like(self) -> None:
        assert escape_like("100%") == "100" + LIKE_ESCAPE + "%"
        assert escape_like("run_id") == "run" + LIKE_ESCAPE + "_id"

    def test_the_escape_character_escapes_itself_first(self) -> None:
        """Otherwise a backslash the person typed would escape the character
        after it, and the wildcard would come back."""
        typed = "a" + LIKE_ESCAPE + "%b"
        assert escape_like(typed) == "a" + LIKE_ESCAPE * 2 + LIKE_ESCAPE + "%b"

    def test_ordinary_text_is_untouched(self) -> None:
        assert escape_like("Réserver la salle") == "Réserver la salle"
        assert escape_like("") == ""

    def test_the_escape_character_is_the_one_sql_is_told_about(self) -> None:
        """A term escaped with one character and matched with another means
        nothing at all: the caller passes this very value as ``escape=``."""
        assert LIKE_ESCAPE == "\\"


class TestSearchWords:
    """A search over the person's words is read word by word (ADR-417 amendment 2026-12-24)."""

    def test_the_server_and_the_page_cut_a_search_into_the_same_words(self) -> None:
        """ONE table of cases, read by this splitter and by the browser's
        (``apps/web/src/lib/utils.ts::searchWords``): what the server finds is what
        the page marks."""
        table = (
            Path(repo_root_or_skip())
            / "apps"
            / "web"
            / "src"
            / "lib"
            / "__tests__"
            / "search-words.cases.json"
        )
        cases = json.loads(table.read_text(encoding="utf-8"))["cases"]
        assert cases, "the table of cases is empty"

        read = {case["search"]: list(search_words(case["search"])) for case in cases}

        assert read == {case["search"]: case["words"] for case in cases}

    def test_a_word_is_never_cut_inside(self) -> None:
        """What stands INSIDE a word is the person's: a sign, a unit, an apostrophe."""
        assert search_words("aujourd'hui c++ 3,5% rendez-vous") == (
            "aujourd'hui",
            "c++",
            "3,5%",
            "rendez-vous",
        )


class TestEveryWord:
    """Every word of a search is looked for, the text folded ONCE whatever their number.

    What a search FINDS is proven on PostgreSQL (``tests/integration/domains``); here,
    what the fast gate can hold: the shape the measures decided, and the refusals.
    """

    def test_the_text_is_folded_once_whatever_the_number_of_words(self) -> None:
        """One fold of the text for the whole search: measured faster than one a word."""
        one_column = _compiled(containing_every_word("devis toiture hôtel", _CONTENT))
        several = _compiled(containing_every_word("devis toiture", _TITLE, _CONTENT))

        assert one_column.count("unaccent(content)") == 1
        assert "ILIKE ALL" in one_column
        # A word in the title and another in the content: one text, folded once.
        assert several.count("unaccent(concat_ws(") == 1

    @pytest.mark.parametrize(
        ("condition", "typed"),
        [
            (containing(_CONTENT, "50％ mon_projet"), {"50％ mon_projet"}),
            (
                containing_every_word("50％ mon_projet", _CONTENT),
                {"50％", "mon_projet"},
            ),
        ],
        ids=["one_string", "every_word"],
    )
    def test_a_wildcard_is_escaped_after_the_fold_never_before(
        self, condition: ClauseElement, typed: set[str]
    ) -> None:
        """``unaccent()`` folds ``％`` to ``%``: escaped first, a wildcard came out of the fold.

        What was typed reaches the server as typed, and the server escapes what it
        folded (the proof on PostgreSQL: ``test_discussion_search``).
        """
        compiled = condition.compile(dialect=postgresql.dialect())

        sent = {value for value in compiled.params.values() if len(value) > 2}
        assert sent == typed
        assert "replace(replace(replace(unaccent(" in str(compiled)

    @pytest.mark.parametrize("blank", ["", "   ", "\u00a0\u3000"])
    def test_a_blank_search_is_refused_rather_than_matching_every_row(self, blank: str) -> None:
        """``ALL`` over no pattern is true of every row: the primitive itself refuses."""
        with pytest.raises(ValueError):
            containing_every_word(blank, _CONTENT)
        with pytest.raises(ValueError):
            first_position(_CONTENT, blank)

    def test_a_search_names_at_least_one_text(self) -> None:
        with pytest.raises(ValueError):
            containing_every_word("devis")

    def test_the_first_word_found_places_an_extract(self) -> None:
        """The earliest of the words' positions, whichever word it is; none found reads 0."""
        sql = _compiled(first_position(_CONTENT, "devis toiture"))

        assert sql.count("strpos(") == 2
        assert "least(" in sql and "nullif(" in sql and "coalesce(" in sql
