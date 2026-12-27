"""The words an application operation sends to somebody say a model wrote them (spec 2026-12-22).

The rule alone, with no database: what a person writes is untouched, what a lived-in account
writes is signed within the bound of the field, and a text with no room left is refused with
the room it has — never shortened. The operations that go through it are played on PostgreSQL
(``tests/integration/domains/resident/test_outward_operations_pg.py``).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.core.i18n import language_scope
from src.domains.agents.api.resident_scope import lived_in_turn_ctx
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.outward_words import OutwardWordsTooLong, outward_words
from src.domains.agents.authority.disclosure import disclosure_sentence, room_for_words

pytestmark = pytest.mark.unit

_FR = disclosure_sentence("fr")


@pytest.fixture(autouse=True)
def _in_french() -> Iterator[None]:
    with language_scope("fr"):
        yield


@pytest.fixture
def a_model() -> Iterator[None]:
    held = lived_in_turn_ctx.set(True)
    yield
    lived_in_turn_ctx.reset(held)


@pytest.mark.parametrize("words", ["Bonjour.", "", None])
def test_a_person_s_words_are_what_they_wrote(words: str | None) -> None:
    assert outward_words(words, limit=20) is words


@pytest.mark.usefixtures("a_model")
def test_a_model_s_words_say_it_once_in_the_account_s_language() -> None:
    signed = outward_words("Bonjour.", limit=500)

    assert signed == f"Bonjour.\n\n{_FR}"
    assert outward_words(signed, limit=500) == signed, "a revised proposal is prepared again"


@pytest.mark.usefixtures("a_model")
@pytest.mark.parametrize("nothing", [None, ""])
def test_with_no_words_the_sentence_stands_alone(nothing: str | None) -> None:
    assert outward_words(nothing, limit=500) == _FR


@pytest.mark.usefixtures("a_model")
def test_a_text_with_no_room_left_is_refused_and_its_room_is_said() -> None:
    limit = len(_FR) + 40
    room = room_for_words(limit, "fr")

    signed = outward_words("x" * room, limit=limit)
    assert signed is not None and len(signed) == limit
    with pytest.raises(OutwardWordsTooLong) as refused:
        outward_words("x" * (room + 1), limit=limit)

    assert isinstance(refused.value, CommandRejected)
    assert refused.value.code == "CONSTRAINT_VIOLATION"
    assert f"at most {room} characters" in refused.value.model_message
