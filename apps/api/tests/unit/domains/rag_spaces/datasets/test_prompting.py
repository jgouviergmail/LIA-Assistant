"""What the two calls of a transcription are told: the rules once, the data apart."""

from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from src.core.constants import DYNAMIC_CONTEXT_MARKER
from src.domains.rag_spaces.datasets.prompting import transcription_messages, type_messages
from src.domains.rag_spaces.datasets.record_type import FieldSpec, RecordType

pytestmark = pytest.mark.unit

SHEET_TYPE = RecordType(
    record_is="one discipline of one evaluation sheet",
    document_fields=[FieldSpec(name="member", meaning="whom the sheet is about")],
    record_fields=[
        FieldSpec(name="discipline", meaning="the discipline"),
        FieldSpec(name="score", meaning="the score, as written"),
    ],
)
PURPOSE = "Every score of every sheet of the club {with braces}"


def test_the_type_decision_is_told_the_request_and_each_extract_with_its_whole_size() -> None:
    system, human = type_messages(PURPOSE, [(120, "Fiche de Camille"), (4_000, "Fiche {de} Noé")])

    assert isinstance(system, SystemMessage) and isinstance(human, HumanMessage)
    # The rules are the static part, the set's own data the question.
    assert "ONE record type" in system.text and PURPOSE not in system.text
    assert system.text.rstrip().splitlines()[-1].startswith(DYNAMIC_CONTEXT_MARKER)
    assert human.text.startswith(f"Request:\n{PURPOSE}\n")
    assert "--- extract of a document (120 characters in all) ---\nFiche de Camille" in human.text
    assert "--- extract of a document (4000 characters in all) ---\nFiche {de} Noé" in human.text


def test_a_transcription_reads_its_record_type_and_its_document_as_data() -> None:
    system, human = transcription_messages(SHEET_TYPE, PURPOSE, "Nage libre | 16,28 {x}")

    # The record type and what the records serve are the set's: every document of the set
    # is asked under the same static part.
    assert '"record_is": "one discipline of one evaluation sheet"' in system.text
    assert '"name": "score"' in system.text and PURPOSE in system.text
    assert human.text == "Document:\nNage libre | 16,28 {x}"
    # A first pass is told nothing of a repair.
    assert "A check found lines" not in system.text and "furniture" not in system.text
    other, _ = transcription_messages(SHEET_TYPE, PURPOSE, "Brasse | 12,5")
    assert other.text == system.text


def test_a_repair_is_told_the_lines_it_missed_by_their_numbers() -> None:
    first, _ = transcription_messages(SHEET_TYPE, PURPOSE, "a\nb")

    system, human = transcription_messages(
        SHEET_TYPE, PURPOSE, "Nage libre | 16,28\nPapillon | 15,04", [(7, "Papillon | 15,04")]
    )

    assert "A check found lines of the document that your answer does not hold" in system.text
    # The rules of a first pass stand whole in a repair, before its own note.
    assert system.text.startswith(first.text.rsplit("\n", 1)[0].rstrip())
    assert human.text == (
        "Document:\nNage libre | 16,28\nPapillon | 15,04\n\n"
        "Lines your answer does not hold:\n[7] Papillon | 15,04"
    )
