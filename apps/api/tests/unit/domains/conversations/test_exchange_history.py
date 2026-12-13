"""What the exchange history keeps of an archived message (ADR-416).

The history is the weak memory: everything that was said in a discussion, by the person
and by LIA, dated, kept beyond a reset. « Everything that was said » is decided here,
once, on what the archive itself declares of a row — never on its words.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.constants import CONVERSATION_RUN_ID_MAX_LENGTH, EXCHANGE_HISTORY_KIND_MAX_CHARS
from src.core.field_names import FIELD_IS_AUTOMATED_SOURCE, FIELD_RUN_ID
from src.domains.conversations.exchange_history import (
    ExchangeAuthor,
    exchange_of,
    words_of,
)

pytestmark = pytest.mark.unit


def _said(
    role: str,
    metadata: dict[str, Any] | None = None,
    *,
    hidden: bool = False,
    administration_notice: bool = False,
) -> Any:
    return exchange_of(role, metadata, hidden=hidden, administration_notice=administration_notice)


class TestWhoSaidIt:
    def test_the_person_s_message_is_theirs(self) -> None:
        said = _said("user", {FIELD_RUN_ID: "run-1"})

        assert said is not None
        assert (said.author, said.kind, said.automated, said.run_id) == (
            ExchangeAuthor.PERSON,
            None,
            False,
            "run-1",
        )

    def test_an_answer_is_lia_s(self) -> None:
        said = _said("assistant", {FIELD_RUN_ID: "run-1"})

        assert said is not None
        assert (said.author, said.run_id) == (ExchangeAuthor.LIA, "run-1")

    @pytest.mark.parametrize("role", ["system", "tool", ""])
    def test_a_row_neither_of_them_wrote_is_no_exchange(self, role: str) -> None:
        assert _said(role) is None

    def test_a_row_with_no_metadata_is_still_an_exchange(self) -> None:
        said = _said("user", None)

        assert said is not None
        assert (said.kind, said.automated, said.run_id) == (None, False, None)


class TestWhatIsLeftOut:
    def test_a_hidden_row_is_a_run_s_brief_not_an_exchange(self) -> None:
        assert _said("user", {FIELD_RUN_ID: "run-1"}, hidden=True) is None
        assert _said("assistant", {FIELD_RUN_ID: "run-1"}, hidden=True) is None

    def test_a_notice_of_the_instance_s_administration_is_left_out(self) -> None:
        """Its archiver declares it: the history reads no notification registry."""
        notice = {"type": "proactive_interest", FIELD_RUN_ID: "run-1"}

        assert _said("assistant", notice, administration_notice=True) is None

    @pytest.mark.parametrize(
        "kind", ["reminder_notification", "live_turn", "proactive_interest", "proactive_unknown"]
    )
    def test_a_named_row_nobody_declared_a_notice_is_something_lia_said(self, kind: str) -> None:
        """A name excludes nothing: only the archiver's declaration does."""
        said = _said("assistant", {"type": kind})

        assert said is not None
        assert (said.author, said.kind) == (ExchangeAuthor.LIA, kind)


class TestWhatIsKeptOfIt:
    def test_a_routine_s_replayed_instruction_is_marked(self) -> None:
        said = _said("user", {FIELD_IS_AUTOMATED_SOURCE: True, FIELD_RUN_ID: "run-9"})

        assert said is not None
        assert (said.author, said.automated) == (ExchangeAuthor.PERSON, True)

    @pytest.mark.parametrize("value", [None, False, "true", "false", 1, {"a": 1}])
    def test_only_a_declared_true_marks_a_replayed_instruction(self, value: object) -> None:
        """The mark is a boolean the archive wrote, never the truthiness of a value."""
        said = _said("user", {FIELD_IS_AUTOMATED_SOURCE: value})

        assert said is not None
        assert said.automated is False

    @pytest.mark.parametrize("value", [None, 7, {"a": 1}, ""])
    def test_a_kind_that_is_no_word_is_no_kind(self, value: object) -> None:
        said = _said("assistant", {"type": value})

        assert said is not None
        assert said.kind is None

    def test_a_kind_is_a_bounded_label(self) -> None:
        said = _said("assistant", {"type": "k" * 500})

        assert said is not None
        assert said.kind == "k" * EXCHANGE_HISTORY_KIND_MAX_CHARS

    @pytest.mark.parametrize("value", [None, 12, "", "r" * (CONVERSATION_RUN_ID_MAX_LENGTH + 1)])
    def test_a_run_id_that_cannot_be_one_is_none_never_a_cut_identifier(
        self, value: object
    ) -> None:
        said = _said("user", {FIELD_RUN_ID: value})

        assert said is not None
        assert said.run_id is None


class TestTheWords:
    async def test_the_person_s_words_are_kept_as_typed_even_when_they_hold_markup(self) -> None:
        typed = "<div class='x'>is this a tag?</div> I typed it"

        assert await words_of(ExchangeAuthor.PERSON, typed) == typed

    async def test_a_markdown_answer_is_kept_as_written(self) -> None:
        answer = "## Plan\n\n- one\n- two with a `<div>` in code"

        assert await words_of(ExchangeAuthor.LIA, answer) == answer

    async def test_an_html_answer_is_kept_as_its_words(self) -> None:
        card = (
            '<div class="lia-response"><h2>Weather</h2>'
            "<p>Sunny, <strong>21 °C</strong>.</p>"
            '<span class="material-symbols-outlined">sunny</span></div>'
        )

        words = await words_of(ExchangeAuthor.LIA, card)

        assert "<" not in words
        assert "Weather" in words
        assert "21 °C" in words
        # An icon's ligature name is no word of the answer.
        assert "sunny" not in words.replace("Sunny", "")
