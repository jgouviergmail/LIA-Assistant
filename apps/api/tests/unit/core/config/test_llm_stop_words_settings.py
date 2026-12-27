"""The stop words an operator declares for a compatible gateway (ADR-275).

A reply that ends on a word LIA does not know is read as an interruption, and its answer
withheld: right for a provider's new way to stop, wrong for a gateway that ends EVERY
answer on a word of its own. Its operator declares that word; the setting holds words, a
few of them, and the application refuses to start on anything else.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config.llm import LLMSettings
from src.core.constants import LLM_FINISHED_STOP_WORDS_MAX, MODEL_STOP_WORD_LOG_MAX_CHARS

pytestmark = pytest.mark.unit

_VARIABLE = "LLM_FINISHED_STOP_WORDS"


def _declared(monkeypatch: pytest.MonkeyPatch, value: str | None) -> object:
    if value is None:
        monkeypatch.delenv(_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(_VARIABLE, value)
    return LLMSettings().llm_finished_stop_words


def test_no_word_is_declared_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _declared(monkeypatch, None) == []


def test_an_empty_value_declares_none(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _declared(monkeypatch, "") == []
    assert _declared(monkeypatch, " , ,") == []


def test_the_words_are_read_from_one_comma_separated_line(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _declared(monkeypatch, " eos , end_of_text,eos ") == ["eos", "end_of_text"]


def test_a_word_keeps_its_case(monkeypatch: pytest.MonkeyPatch) -> None:
    """Providers write their words in their own case (``STOP``, ``end_turn``): no folding."""
    assert _declared(monkeypatch, "EOS,eos") == ["EOS", "eos"]


@pytest.mark.parametrize(
    "value",
    [
        "two words",
        "tab\tbed",
        "x" * (MODEL_STOP_WORD_LOG_MAX_CHARS + 1),
        ",".join(f"word{index}" for index in range(LLM_FINISHED_STOP_WORDS_MAX + 1)),
    ],
    ids=["a space inside", "a control character", "too long", "too many"],
)
def test_what_is_not_a_short_list_of_words_stops_the_boot(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(_VARIABLE, value)

    with pytest.raises(ValidationError):
        LLMSettings()
