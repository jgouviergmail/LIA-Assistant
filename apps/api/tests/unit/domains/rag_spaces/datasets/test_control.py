"""A transcription is held to its document, line by line, by code and never by a model.

The check answers two questions a model cannot be trusted with about its own work: does the
transcription hold everything the document says (every line holding a number has its numbers,
every sentence is there), and does it say nothing the document does not write.

Measured 2026-12-23 on a real set of documents: a transcription the check declared whole
showed 246 to 247 of 247 decimal values and 109 of 109 reference remarks in the page built on
it; the one run at 246 was the one the check had declared a line short.
"""

from __future__ import annotations

import pytest

from scripts.rag_bench.whole_documents_corpus import corpus
from src.domains.rag_spaces.datasets.control import (
    Remark,
    Spelling,
    Transcript,
    Written,
    check_transcript,
)

pytestmark = pytest.mark.unit

SHEET = """\
Club nautique des Trois Vallées
4 allée des Saules - 38200 Vienne - Tél. 04 74 00 00 00
FICHE D'ÉVALUATION DU 1ER TRIMESTRE - Saison 2023-2024
Nageur : Camille Vasseur          Groupe : Groupe Avenirs
Épreuve | Entraîneur | Note du nageur | Moyenne du groupe | Appréciation
Nage libre | M. Roche | 16,28 | 12,92 | Trimestre sérieux en nage libre : la technique de bras progresse, il faut maintenir cet effort.
Dos crawlé | Mme Perrin | 14,72 | 9,82 | Bilan correct en dos crawlé : le souffle tient mieux sur la distance du bassin.
Comité technique : trimestre sérieux pour Camille, la coulée demande encore du travail cette saison.
Page 1 sur 1
"""
ADDRESS, FREESTYLE, BACKSTROKE, COMMITTEE, FOOTER = 1, 5, 6, 7, 8

FREESTYLE_RECORD = {
    "discipline": "Nage libre",
    "coach": "M. Roche",
    "score": "16,28",
    "group_average": "12,92",
    "remark": (
        "Trimestre sérieux en nage libre : la technique de bras progresse, il faut maintenir "
        "cet effort."
    ),
}
BACKSTROKE_RECORD = {
    "discipline": "Dos crawlé",
    "coach": "Mme Perrin",
    "score": "14,72",
    "group_average": "9,82",
    "remark": "Bilan correct en dos crawlé : le souffle tient mieux sur la distance du bassin.",
}
COMMITTEE_REMARK = Remark(
    about="the technical committee",
    text=(
        "Comité technique : trimestre sérieux pour Camille, la coulée demande encore du travail "
        "cette saison."
    ),
)


def _transcript(
    records: list[dict[str, str]] | None = None, remarks: list[Remark] | None = None
) -> Transcript:
    return Transcript(
        document={"member": "Camille Vasseur", "season": "2023-2024", "quarter": "1er trimestre"},
        records=[FREESTYLE_RECORD, BACKSTROKE_RECORD] if records is None else records,
        remarks=[COMMITTEE_REMARK] if remarks is None else remarks,
    )


def test_a_faithful_transcription_misses_only_the_page_s_furniture() -> None:
    check = check_transcript(SHEET, _transcript())

    # The address and the page number hold numbers no record carries: they are missed
    # until the transcriber says they are furniture; nothing else is.
    assert check.missing == (ADDRESS, FOOTER)
    assert (check.figure_lines, check.figure_lines_held) == (5, 3)
    assert (check.sentences, check.sentences_held) == (3, 3)
    assert (check.values, check.unwritten) == (14, ())
    assert check.unresolved == (ADDRESS, FOOTER)


def test_a_row_of_figures_and_a_sentence_is_one_checked_line() -> None:
    check = check_transcript(SHEET, _transcript())

    # Two rows hold figures AND a remark: each is counted among the figure lines and
    # among the sentences, and is ONE line of the document all the same.
    assert check.figure_lines + check.sentences == 8
    assert check.checked == 6
    assert check.checked - len(check.missing) == 4


def test_lines_declared_furniture_are_counted_apart_and_only_if_they_were_missed() -> None:
    check = check_transcript(SHEET, _transcript(), furniture={ADDRESS, FOOTER, FREESTYLE})

    # A line the transcription holds cannot be declared away: only a missed one counts.
    assert check.missing == check.furniture == (ADDRESS, FOOTER)
    assert check.unresolved == ()


def test_a_record_left_out_is_missed_with_its_line() -> None:
    check = check_transcript(SHEET, _transcript(records=[FREESTYLE_RECORD]))

    assert BACKSTROKE in check.missing
    assert (check.figure_lines_held, check.sentences_held) == (2, 2)


def test_a_figure_is_the_same_with_a_comma_or_a_point_and_no_other() -> None:
    pointed = check_transcript(
        SHEET, _transcript(records=[{**FREESTYLE_RECORD, "score": "16.28"}, BACKSTROKE_RECORD])
    )
    rounded = check_transcript(
        SHEET, _transcript(records=[{**FREESTYLE_RECORD, "score": "16,3"}, BACKSTROKE_RECORD])
    )

    assert FREESTYLE not in pointed.missing
    # A rounded figure is not the document's: its line is missed AND the value is unwritten.
    assert FREESTYLE in rounded.missing
    assert rounded.unwritten == ("16,3",)


def test_a_sentence_cut_short_is_missed() -> None:
    cut = {**BACKSTROKE_RECORD, "remark": "Bilan correct en dos crawlé."}

    check = check_transcript(SHEET, _transcript(records=[FREESTYLE_RECORD, cut]))

    assert BACKSTROKE in check.missing
    assert check.sentences_held == 2
    # What it kept is the document's own words: cut, not invented.
    assert check.unwritten == ()


def test_a_remark_left_out_is_missed() -> None:
    check = check_transcript(SHEET, _transcript(remarks=[]))

    assert COMMITTEE in check.missing


def test_a_remark_reworded_in_its_middle_is_missed_and_said_not_written() -> None:
    reworded = {
        **BACKSTROKE_RECORD,
        "remark": "Bilan correct en dos crawlé : le souffle tient bien sur la distance du bassin.",
    }

    check = check_transcript(SHEET, _transcript(records=[FREESTYLE_RECORD, reworded]))

    # One word changed in the middle of a short sentence leaves too little of it word for
    # word: the line is asked again, and the value is said not to be the document's.
    assert BACKSTROKE in check.missing
    assert check.unwritten == (reworded["remark"],)


QUOTE = """\
Devis n° 2025-041 du 12/03/2025
Client : Société Horizon Transports - Réfection de la toiture du bâtiment B
Délai de réalisation : 4 semaines à compter de la commande. Garantie décennale incluse.
"""
CLIENT, DELAY = 1, 2


def _quote(**document: str) -> Transcript:
    return Transcript(
        document={"number": "2025-041", "date": "12/03/2025", **document}, records=[], remarks=[]
    )


def test_a_line_given_to_several_fields_is_held() -> None:
    check = check_transcript(
        QUOTE,
        _quote(
            client="Société Horizon Transports",
            work="Réfection de la toiture du bâtiment B",
            delay="4 semaines à compter de la commande",
            warranty="Garantie décennale incluse",
        ),
    )

    # A transcriber gives the parts of a line to the fields they belong to, and leaves
    # the labels out: the line is held all the same.
    assert check.missing == ()
    assert (check.sentences, check.sentences_held) == (2, 2)


def test_a_line_whose_part_is_left_out_is_missed() -> None:
    check = check_transcript(
        QUOTE,
        _quote(client="Société Horizon Transports", delay="4 semaines à compter de la commande"),
    )

    # The work the first line names and the warranty of the second are in no value.
    assert check.missing == (CLIENT, DELAY)


def test_a_sentence_is_not_held_by_the_short_values_it_happens_to_contain() -> None:
    # The remark names the discipline and the member, which other values hold: it is still
    # a sentence nothing carries.
    check = check_transcript(SHEET, _transcript(remarks=[Remark(about="", text="Camille")]))

    assert COMMITTEE in check.missing


def test_a_slash_inside_a_date_cuts_no_cell() -> None:
    title = "Réunion du bureau de l'association du 13/01/2025 au 15/01/2025"
    dated = Transcript(document={"from": "13/01/2025", "to": "15/01/2025"}, records=[], remarks=[])

    check = check_transcript(title, dated)

    # Cut at its slashes, the line would open on a cell of eight words with one number: a
    # sentence nothing carries. Whole, it holds two dates and seven words in a row.
    assert (check.sentences, check.missing) == (0, ())


DECISION = (
    "Le bureau décide de reconduire le contrat d'assurance des locaux pour un an. "
    "Responsable : Mme Arnaud. Échéance : 23/08/2025."
)


def _decided(decision: str) -> Transcript:
    record = {"decision": decision, "responsible": "Mme Arnaud", "deadline": "23/08/2025"}
    return Transcript(document={}, records=[record], remarks=[])


def test_a_cell_that_writes_several_numbers_is_held_by_its_numbers_alone() -> None:
    trimmed = check_transcript(DECISION, _decided("reconduire le contrat d'assurance des locaux"))
    dropped = check_transcript(DECISION, _decided(""))

    # A KNOWN LIMIT, kept on a measurement (2026-12-24): a date writes three numbers, so
    # the line is read as a row of figures and its words are not checked. Reading every
    # long run of words as a sentence caught this trimmed decision, and read as missing
    # the legal line of every invoice of the bench (« Règlement à 30 jours ... Indemnité
    # forfaitaire de recouvrement : 40 euros », given whole to three fields whose names
    # are its labels): five repairs for nothing, four lines said missing that were not.
    assert (trimmed.sentences, trimmed.missing) == (0, ())
    assert (dropped.sentences, dropped.missing) == (0, ())


@pytest.mark.parametrize(
    ("line", "fields"),
    [
        (
            "Total HT 1 250,00 TVA 20 % 250,00 Total TTC 1 500,00",
            {"net": "1 250,00", "rate": "20 %", "tax": "250,00", "gross": "1 500,00"},
        ),
        (
            "Règlement à 30 jours fin de mois. Pénalités de retard : trois fois le taux "
            "d'intérêt légal. Indemnité forfaitaire de recouvrement : 40 euros.",
            {
                "terms": "30 jours fin de mois",
                "penalty": "trois fois le taux d'intérêt légal",
                "indemnity": "40 euros",
            },
        ),
    ],
)
def test_a_row_of_labels_and_figures_is_no_sentence(line: str, fields: dict[str, str]) -> None:
    check = check_transcript(line, Transcript(document=fields, records=[], remarks=[]))

    # Its labels became the names of the fields: nothing has to carry them.
    assert (check.sentences, check.missing) == (0, ())


@pytest.mark.parametrize(
    "headers",
    [
        "Note du nageur / Moyenne du groupe / Appréciation de l'entraîneur",
        # A legend written without a space around its slashes (measured 2026-12-24 on a
        # real set: such a line, repeated on every page, read as 35 missing sentences when
        # only a spaced slash parted cells).
        "Niveau acquis/en cours d'acquisition/non acquis/absent ou dispensé du contrôle",
    ],
)
def test_cells_parted_by_a_slash_are_cells_spaced_or_not(headers: str) -> None:
    check = check_transcript(headers, Transcript(document={}, records=[], remarks=[]))

    assert (check.sentences, check.missing) == (0, ())


def test_a_row_of_short_cells_is_no_sentence() -> None:
    # The column headers hold nine words and no sentence: nothing has to carry them.
    check = check_transcript(SHEET, _transcript())

    assert 4 not in check.missing
    assert check.sentences == 3


def test_a_value_the_document_does_not_write_is_given_as_transcribed() -> None:
    invented = {**FREESTYLE_RECORD, "coach": "M. Durand"}

    check = check_transcript(SHEET, _transcript(records=[invented, BACKSTROKE_RECORD]))

    assert check.unwritten == ("M. Durand",)
    # The line is still held: its numbers and its sentence are there.
    assert FREESTYLE not in check.missing


def test_a_value_written_in_other_accents_case_or_punctuation_is_the_document_s() -> None:
    respelled = {**FREESTYLE_RECORD, "discipline": "nage libre", "coach": "M Roche"}

    check = check_transcript(SHEET, _transcript(records=[respelled, BACKSTROKE_RECORD]))

    assert check.unwritten == ()


def test_the_transcriber_s_own_label_of_a_remark_is_never_checked() -> None:
    labelled = Remark(about="words no document holds anywhere", text=COMMITTEE_REMARK.text)

    check = check_transcript(SHEET, _transcript(remarks=[labelled]))

    assert check.unwritten == ()


def test_an_empty_transcription_misses_every_line_that_says_something() -> None:
    check = check_transcript(SHEET, Transcript(document={}, records=[], remarks=[]))

    assert check.missing == (ADDRESS, 2, FREESTYLE, BACKSTROKE, COMMITTEE, FOOTER)
    assert (check.figure_lines_held, check.sentences_held, check.values) == (0, 0, 0)


def test_an_empty_field_is_no_value() -> None:
    blank = {**FREESTYLE_RECORD, "coach": ""}

    check = check_transcript(SHEET, _transcript(records=[blank, BACKSTROKE_RECORD]))

    assert (check.values, check.unwritten) == (13, ())


def test_a_value_of_one_character_still_carries_its_number() -> None:
    # A quantity is one digit long: too short to be looked up, never too short to count.
    row = "Batterie 70 Ah | 2 | 137,09 | 274,18\n"
    record = {"item": "Batterie 70 Ah", "quantity": "2", "price": "137,09", "total": "274,18"}

    check = check_transcript(row, Transcript(document={}, records=[record], remarks=[]))

    assert (check.missing, check.figure_lines_held, check.values) == ((), 1, 3)


def test_digits_glued_to_a_letter_are_a_word_not_a_number() -> None:
    check = check_transcript("Fiche du 1ER trimestre, groupe T1\n", Transcript({}, [], []))

    assert (check.figure_lines, check.missing) == (0, ())


def test_a_sentence_in_a_script_written_without_spaces_is_held_like_any_other() -> None:
    sentence = "评语：本学期游泳技术进步明显，需要继续保持训练强度。"

    whole = check_transcript(sentence, Transcript({}, [], [Remark(about="", text=sentence)]))
    cut = check_transcript(sentence, Transcript({}, [], [Remark(about="", text="评语：本学期")]))

    assert (whole.sentences, whole.sentences_held, whole.missing) == (1, 1, ())
    assert (cut.sentences_held, cut.missing) == (0, (0,))


@pytest.mark.parametrize("family", ["sheet", "invoice", "statement", "quote"])
def test_the_corpus_own_records_hold_every_line_of_a_document_of_records(family: str) -> None:
    # The fictional corpus knows what each document holds: that transcription leaves no
    # sentence out and writes nothing the document does not.
    document = next(d for d in corpus() if d.family == family)
    transcript = Transcript(
        document=dict(document.identity),
        records=[dict(record) for record in document.records],
        remarks=[Remark(about="", text=remark) for remark in document.remarks],
    )

    check = check_transcript(document.text, transcript)

    assert check.unwritten == ()
    # The corpus keeps what an answer must show, not every word of the page: what is missed
    # is a line no record carries (an address, a total, a legal notice), never a record's
    # own line nor a remark's.
    lines = document.text.splitlines()
    own = [next(iter(record.values())) for record in document.records] + list(document.remarks)
    for index in check.missing:
        assert not any(value in lines[index] for value in own), lines[index]
    assert check.figure_lines_held >= len(document.records)


SHOWN = (
    "Fiche de Camille Vasseur — Trimestre 1\n"
    "Nage libre\t16,28\tTrès bonne glisse, un virage à travailler avant la compétition.\n"
    "Dos crawlé\t14,5\tDes progrès réguliers."
)


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ("Nage libre", True),
        # A respelling, a line break or a mark apart, the text still writes the value.
        ("NAGE  LIBRE", True),
        ("dos crawle", True),
        ("Très bonne glisse : un virage à travailler, avant la compétition", True),
        ("Camille Vasseur Trimestre 1", True),
        ("Brasse", False),
        ("Très bonne glisse, un départ à revoir pendant les prochaines séances.", False),
    ],
)
def test_a_text_writes_a_value_a_respelling_apart(value: str, written: bool) -> None:
    text = Written(SHOWN)

    assert text.writes(value) is written
    # Looked up in many texts, a value is spelled once: the answer is the same.
    assert text.spells(Spelling.of(value)) is written
