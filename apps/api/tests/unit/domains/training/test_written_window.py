"""A written training call can leave its earliest turns out, and says so outside the scene.

32 turns of up to 12 000 characters outgrow a small slot window (simulated 24 Nov 2026: refused
on 32 768 and 128 000 tokens). The call is rendered with its ``n`` earliest turns left out: its
system prompt never changes, the line saying how many stands before the private context, never
inside it, and a debrief is told to debrief only what it read.
"""

from typing import Any

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from src.core.training import TrainingFeature
from src.domains.training.evidence import Evidence
from src.domains.training.features import training_policy
from src.domains.training.history_window import omitted_note
from src.domains.training.language_quarter import eligible_dialogue
from src.domains.training.language_schemas import HelpRequest
from src.domains.training.schemas import AttemptContent, Preparation
from tests.helpers.language_sessions import card, preparation, turn
from tests.helpers.training_calls import WRAPPER, read_by

pytestmark = pytest.mark.unit

_LANGUAGE = training_policy(TrainingFeature.LANGUAGE)
_THEATRE = training_policy(TrainingFeature.THEATRE)


def _exchange(pieces: int) -> list[Evidence]:
    return [
        turn(
            f"Turno {index}",
            speaker="person" if index % 2 == 0 else "actor",
            sequence=index + 1,
        )
        for index in range(pieces)
    ]


def _language(pieces: int = 6) -> AttemptContent:
    content = AttemptContent(preparation=preparation())
    content.card = card()
    content.evidence = _exchange(pieces)
    content.help_request = HelpRequest(kind="ask", question="Come si dice ?")
    return content


def _split(messages: list[SystemMessage | HumanMessage]) -> tuple[str, str, dict[str, Any]]:
    """The system prompt, what precedes the human message's private data, and what it read."""
    system, human = (str(message.content) for message in messages)
    before = human.split(WRAPPER, 1)[0]
    return system, before, read_by([system, human])


@pytest.mark.parametrize("purpose", ["actor", "help", "feedback"])
def test_a_language_call_reads_the_latest_turns_and_is_told_how_many(purpose: str) -> None:
    content = _language()
    whole_system, whole_before, whole = _split(_LANGUAGE.messages_for(purpose, content, "de"))
    system, before, partial = _split(_LANGUAGE.messages_for(purpose, content, "de", omitted=2))
    assert system == whole_system
    assert whole_before == ""
    assert before == omitted_note(2, debrief=purpose == "feedback") + "\n\n"
    read = [piece["id"] for piece in partial["dialogue"]]
    assert read == [str(piece.id) for piece in eligible_dialogue(content.evidence)[2:]]
    assert {key: value for key, value in partial.items() if key != "dialogue"} == {
        key: value for key, value in whole.items() if key != "dialogue"
    }


def test_nothing_left_out_renders_what_the_call_always_sent() -> None:
    content = _language()
    for purpose in ("actor", "help", "feedback", "prepare"):
        assert _LANGUAGE.messages_for(purpose, content, "de", omitted=0) == (
            _LANGUAGE.messages_for(purpose, content, "de")
        )


def test_a_call_that_reads_no_conversation_says_nothing_of_one() -> None:
    content = _language()
    assert _LANGUAGE.messages_for("prepare", content, "de", omitted=3) == (
        _LANGUAGE.messages_for("prepare", content, "de")
    )


@pytest.mark.parametrize("purpose", ["actor", "feedback", "research_during"])
def test_a_rehearsal_call_reads_the_latest_turns_and_is_told_how_many(purpose: str) -> None:
    content = AttemptContent(
        preparation=Preparation(title="Entretien", goal="Rester calme", context="Un bureau")
    )
    content.evidence = _exchange(5)
    whole_system, _, whole = _split(_THEATRE.messages_for(purpose, content, "fr"))
    system, before, partial = _split(_THEATRE.messages_for(purpose, content, "fr", omitted=3))
    assert system == whole_system
    assert before == omitted_note(3, debrief=purpose == "feedback") + "\n\n"
    assert [piece["id"] for piece in partial["evidence"]] == [
        str(piece.id) for piece in content.evidence[3:]
    ]
    assert partial["preparation"] == whole["preparation"]


def test_a_record_written_before_the_window_reads_as_read_whole_and_is_written_unchanged() -> None:
    # The session content is encrypted JSON with no migration: what was stored before reads
    # as "nothing left out", and a record that left nothing out is written as it always was.
    piece = turn("Turno 0", speaker="actor")
    stored = piece.model_dump(mode="json")
    assert "omitted_turns" not in stored
    assert Evidence.model_validate(stored).omitted_turns == 0
    later = piece.model_copy(update={"omitted_turns": 4})
    assert Evidence.model_validate(later.model_dump(mode="json")).omitted_turns == 4
