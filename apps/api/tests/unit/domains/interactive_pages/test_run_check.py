"""What a page is held to show of its data, and what its views do show.

A page built on a dataset answers a REQUEST: all the data, some fields of it, or figures
its own code computes. It says which (``data_slot.declared``), and the run of the page holds
it to that: every value it is held to show must be text a person reads in some view.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.interactive_pages.run_check import (
    FieldShown,
    Seen,
    Shows,
    held_to_show,
)

pytestmark = pytest.mark.unit

DATA: list[dict[str, Any]] = [
    {
        "file": "camille-t1.pdf",
        "document": {"member": "Camille Vasseur", "period": "Trimestre 1"},
        "records": [
            {"discipline": "Nage libre", "score": "16,28", "coach": ""},
            {"discipline": "Dos crawlé", "score": "14,50", "coach": "—"},
        ],
        "remarks": [
            {
                "about": "the committee",
                "text": "Un trimestre régulier, une belle progression en dos.",
            }
        ],
    },
    {
        "file": "camille-t2.pdf",
        "document": {"member": "Camille Vasseur", "period": "Trimestre 2"},
        "records": [
            {"discipline": "Nage libre", "score": "17", "coach": ""},
            {"discipline": "Papillon", "score": "12,75", "coach": ""},
        ],
        "remarks": [],
    },
    {
        "file": "camille-t3.pdf",
        "document": {"member": "Camille Vasseur", "period": "Trimestre 3"},
        "records": [{"discipline": "Nage libre", "score": "17,5", "coach": ""}],
        "remarks": [
            {"about": "", "text": "Saison terminée sur un record personnel en nage libre."}
        ],
    },
]

T1 = "Nage libre 16,28\nDos crawlé 14,50\nUn trimestre régulier, une belle progression en dos."
T2 = "Nage libre 17\nPapillon 12,75"
T3 = "Nage libre 17,5\nSaison terminée sur un record personnel en nage libre."


def _fields(seen: Seen) -> dict[str, tuple[int, int]]:
    return {field.name: (field.values, field.shown) for field in seen.fields}


class TestWhatAPageIsHeldToShow:
    def test_a_page_that_declares_nothing_is_held_to_every_record_and_remark(self) -> None:
        held = held_to_show(DATA, None)

        assert held.shows is Shows.EVERYTHING
        assert dict(held.fields) == {
            "discipline": ("Nage libre", "Dos crawlé", "Papillon"),
            "score": ("16,28", "14,50", "17", "12,75", "17,5"),
            "remark.text": (
                "Un trimestre régulier, une belle progression en dos.",
                "Saison terminée sur un record personnel en nage libre.",
            ),
        }
        assert held.unknown == ()

    def test_a_value_that_says_nothing_is_not_held(self) -> None:
        # « coach » is empty or a dash everywhere: there is nothing of it to show.
        assert "coach" not in dict(held_to_show(DATA, None).fields)

    @pytest.mark.parametrize("declaration", ["", "all", "  every field of every document  "])
    def test_a_declaration_that_names_nothing_is_read_as_everything(self, declaration: str) -> None:
        assert held_to_show(DATA, declaration).shows is Shows.EVERYTHING

    def test_declared_fields_are_held_for_every_item_of_their_kind(self) -> None:
        held = held_to_show(DATA, "{score} {remark.text} {document.period} {file}")

        assert held.shows is Shows.FIELDS
        assert dict(held.fields) == {
            "score": ("16,28", "14,50", "17", "12,75", "17,5"),
            "remark.text": (
                "Un trimestre régulier, une belle progression en dos.",
                "Saison terminée sur un record personnel en nage libre.",
            ),
            "document.period": ("Trimestre 1", "Trimestre 2", "Trimestre 3"),
            "file": ("camille-t1.pdf", "camille-t2.pdf", "camille-t3.pdf"),
        }

    def test_a_condition_keeps_the_records_that_have_its_value(self) -> None:
        held = held_to_show(DATA, "{discipline=NAGE LIBRE} {score}")

        assert dict(held.fields) == {"score": ("16,28", "17", "17,5")}
        # A condition a record can be tested by is no name the data lacks.
        assert held.unknown == ()

    def test_a_condition_on_the_document_keeps_what_belongs_to_it(self) -> None:
        held = held_to_show(DATA, "{period=Trimestre 1} {score} {remark.text}")

        assert dict(held.fields) == {
            "score": ("16,28", "14,50"),
            "remark.text": ("Un trimestre régulier, une belle progression en dos.",),
        }

    def test_a_condition_alone_holds_everything_of_what_it_keeps(self) -> None:
        held = held_to_show(DATA, "{discipline=Papillon}")

        assert held.shows is Shows.FIELDS
        assert dict(held.fields)["score"] == ("12,75",)
        assert dict(held.fields)["discipline"] == ("Papillon",)
        # A remark has no discipline: the condition cannot be tested on it, and keeps it.
        assert len(dict(held.fields)["remark.text"]) == 2

    def test_a_name_the_data_does_not_have_is_said(self) -> None:
        held = held_to_show(DATA, "{score} {rank} {club=Dauphins}")

        assert dict(held.fields) == {"score": ("16,28", "14,50", "17", "12,75", "17,5")}
        assert held.unknown == ("rank", "club")

    @pytest.mark.parametrize("declaration", ["part", " PART\n"])
    def test_a_page_that_shows_a_part_is_held_to_nothing(self, declaration: str) -> None:
        held = held_to_show(DATA, declaration)

        assert held.shows is Shows.PART
        # What the data holds is still counted, to SAY how much of it the page shows.
        assert "score" in dict(held.fields)

    def test_what_only_one_document_has_tells_that_document_apart(self) -> None:
        held = held_to_show(DATA, "{discipline} {score}")

        assert [sorted(document.values) for document in held.documents] == [
            ["14,50", "16,28", "Dos crawlé", "Nage libre"],
            ["12,75", "17", "Nage libre", "Papillon"],
            ["17,5", "Nage libre"],
        ]
        assert [sorted(document.own) for document in held.documents] == [
            ["14,50", "16,28", "Dos crawlé"],
            ["12,75", "17", "Papillon"],
            ["17,5"],
        ]

    def test_a_file_saved_twice_is_told_apart_from_the_others_with_its_copy(self) -> None:
        # Neither copy would have anything of its own, and neither could ever be found.
        copies = [
            _sheet("a.pdf", [{"score": "12"}, {"score": "14"}]),
            _sheet("a (1).pdf", [{"score": "12"}, {"score": "14"}]),
            _sheet("c.pdf", [{"score": "14"}]),
        ]

        held = held_to_show(copies, "{score}")

        assert [sorted(document.own) for document in held.documents] == [["12"], ["12"], []]

    @pytest.mark.parametrize(
        ("declaration", "chosen"),
        [
            (None, False),
            ("{score} {remark.text}", False),
            ("part", True),
            ("{period=Trimestre 1}", True),
            ("{score} {discipline=Papillon}", True),
        ],
    )
    def test_a_part_or_a_condition_is_what_chooses_among_the_documents(
        self, declaration: str | None, chosen: bool
    ) -> None:
        assert held_to_show(DATA, declaration).chosen is chosen

    def test_a_value_written_with_spaces_around_it_is_the_same_value(self) -> None:
        # A count told to a person is exact: one town, however a transcription padded it.
        padded = [_sheet("a.pdf", [{"town": "Lyon"}, {"town": "  Lyon "}, {"town": "Nantes"}])]

        assert dict(held_to_show(padded, "{town}").fields) == {"town": ("Lyon", "Nantes")}


def _sheet(file: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    return {"file": file, "document": {}, "records": records, "remarks": []}


class TestWhatItsViewsShow:
    def test_every_view_adds_to_what_was_seen(self) -> None:
        seen = Seen(held_to_show(DATA, None))

        assert seen.add(T1) is False
        assert _fields(seen) == {"discipline": (3, 2), "score": (5, 2), "remark.text": (2, 1)}
        assert seen.documents_absent == 2

        assert seen.add(T2) is False
        assert seen.add(T3) is True
        assert _fields(seen) == {"discipline": (3, 3), "score": (5, 5), "remark.text": (2, 2)}
        assert seen.documents_absent == 0

    def test_a_figure_is_seen_by_its_value_and_a_text_a_respelling_apart(self) -> None:
        seen = Seen(held_to_show(DATA, "{score} {discipline}"))

        done = seen.add("NAGE LIBRE 16.28 · Dos crawle 14.5 · 17,00 · Papillon 12.75 · 17.50")

        assert done is True

    def test_a_figure_shown_rounded_is_not_the_figure(self) -> None:
        seen = Seen(held_to_show(DATA, "{score}"))

        seen.add("16.3 14.5 17 12.8 17.5")

        assert _fields(seen) == {"score": (5, 3)}

    def test_a_remark_cut_short_is_not_shown(self) -> None:
        seen = Seen(held_to_show(DATA, "{remark.text}"))

        seen.add("Un trimestre régulier… Saison terminée sur un record personnel en nage libre.")

        assert _fields(seen) == {"remark.text": (2, 1)}

    def test_a_document_whose_own_values_appear_nowhere_is_absent(self) -> None:
        seen = Seen(held_to_show(DATA, "{score}"))

        seen.add("16,28 14,50 17 12,75")

        assert seen.documents_absent == 1

    def test_a_document_with_nothing_to_tell_it_apart_is_never_counted_absent(self) -> None:
        # Every value of the second document is another's too: nothing a view shows says
        # whether it is there.
        nested = [
            _sheet("a.pdf", [{"score": "12"}, {"score": "15"}]),
            _sheet("b.pdf", [{"score": "12"}]),
        ]
        seen = Seen(held_to_show(nested, "{score}"))

        seen.add("nothing of the data")

        assert seen.documents_absent == 1

    def test_the_numbers_of_a_value_are_all_in_one_view(self) -> None:
        # A date is shown where its day, its month and its year are read together: pieces
        # of it scattered over two views show no date.
        dated = [_sheet("a.pdf", [{"held_on": "12/05/2026"}])]
        scattered = Seen(held_to_show(dated, "{held_on}"))
        together = Seen(held_to_show(dated, "{held_on}"))

        assert scattered.add("Page 12 of the 2026 season") is False
        assert scattered.add("5 swimmers") is False
        assert together.add("Held on 12.05.2026") is True

    @pytest.mark.parametrize(
        "shown", ["16,28 14,50 17 12,75 17,5", "Nage libre · Dos crawlé · Papillon"]
    )
    def test_a_page_is_complete_only_with_every_text_and_every_number(self, shown: str) -> None:
        seen = Seen(held_to_show(DATA, "{score} {discipline}"))

        assert seen.add(shown) is False

    def test_a_page_that_shows_a_part_lacks_nothing_and_is_looked_at_to_its_end(self) -> None:
        # Nothing is held of it, so nothing is missing; but which documents it shows is
        # SAID: one behind a month of a year's tab is not one the page does not show.
        seen = Seen(held_to_show(DATA, "part"))

        assert seen.add("Moyenne de la saison : 15,6") is False
        assert seen.missing is False
        assert _fields(seen)["score"] == (5, 0)

        assert seen.add("\n".join((T1, T2, T3))) is True

    def test_a_page_held_to_its_data_lacks_what_no_view_shows(self) -> None:
        seen = Seen(held_to_show(DATA, None))

        seen.add(T1)

        assert seen.missing is True
        seen.add("\n".join((T2, T3)))
        assert seen.missing is False

    def test_a_page_built_on_no_data_has_nothing_to_show(self) -> None:
        seen = Seen(None)

        assert seen.add("Bonjour") is True
        assert seen.fields == ()
        assert (seen.documents_whole, seen.documents_in_part, seen.documents_absent) == ((), (), 0)
        assert seen.missing is False

    def test_a_field_is_told_by_its_name_and_its_two_counts(self) -> None:
        seen = Seen(held_to_show(DATA, "{score}"))
        seen.add("16,28")

        assert seen.fields == (FieldShown(name="score", values=5, shown=1),)


class TestWhichDocumentsItShows:
    """Whole, in part, or none that can be told: what an answer can state instead of doubting.

    Replayed offline on the eighteen pages the benches kept (2026-12-25), three of them built
    on fifty documents of which three were asked for: the documents wholly on a page were
    exactly those asked for. Of the others a page held no word that was theirs alone, and up
    to 27 % of their values, by coincidence: a date, a small number, a shared label.
    """

    def test_a_document_every_value_of_which_is_shown_is_shown_whole(self) -> None:
        seen = Seen(held_to_show(DATA, "part"))

        seen.add(T1)
        seen.add(T3)

        assert (seen.documents_whole, seen.documents_in_part) == ((0, 2), ())
        assert seen.documents_absent == 1

    def test_a_document_a_word_of_which_is_shown_is_shown_in_part(self) -> None:
        seen = Seen(held_to_show(DATA, "part"))

        seen.add("Nage libre 16,28\nDos crawlé 14,50")
        seen.add("Papillon")

        # The remark of the first is not there, nor any score of the second.
        assert (seen.documents_whole, seen.documents_in_part) == ((), (0, 1))
        assert seen.documents_absent == 1

    def test_a_few_figures_read_by_coincidence_show_nothing_of_a_document(self) -> None:
        # All three figures of a set of minutes were on a page of three bank statements,
        # among six hundred, and none of its words.
        minutes = _sheet(
            "minutes.pdf",
            [
                {"about": "Quorum", "figure": "17"},
                {"about": "Travaux du bassin", "figure": "12,75"},
                {"about": "Élection du bureau", "figure": "3"},
            ],
        )
        seen = Seen(held_to_show([DATA[0], minutes], "part"))

        seen.add(T1 + "\n17 séances, 12,75 km, 3 lignes")

        assert (seen.documents_whole, seen.documents_in_part) == ((0,), ())
        # Nor can it be said to be nowhere: figures of its own are there.
        assert seen.documents_absent == 0

    def test_a_document_shown_without_its_words_is_shown_in_part(self) -> None:
        # « All the scores », and not the remarks: most of the document is there.
        sheets = [
            _sheet("a.pdf", [{"score": s} for s in ("11,5", "12,5", "13,5")] + [{"said": "Bien"}]),
            _sheet("b.pdf", [{"score": s} for s in ("14,5", "15,5", "16,5")] + [{"said": "Bon"}]),
        ]
        seen = Seen(held_to_show(sheets, "part"))

        seen.add("11,5 · 12,5 · 13,5")

        assert (seen.documents_whole, seen.documents_in_part) == ((), (0,))

    def test_another_version_of_a_document_shown_is_not_shown(self) -> None:
        # Most of the first quote is in the second one, and nothing that is its alone.
        quotes = [
            _sheet("quote.pdf", [{"work": "Toiture", "price": "300"}, {"total": "1 200"}]),
            _sheet("quote 2.pdf", [{"work": "Toiture", "price": "300"}, {"total": "1 350"}]),
        ]
        seen = Seen(held_to_show(quotes, "part"))

        seen.add("Toiture 300, total 1 350")

        assert (seen.documents_whole, seen.documents_in_part) == ((1,), ())
        assert seen.documents_absent == 1

    def test_nor_is_a_version_whose_one_own_figure_is_read_by_coincidence(self) -> None:
        # All that is its alone is on the page, and nothing else of it.
        quotes = [
            _sheet("quote.pdf", [{"work": "Toiture", "price": "300"}, {"total": "1 200"}]),
            _sheet("quote 2.pdf", [{"work": "Toiture", "price": "300"}, {"total": "1 350"}]),
        ]
        seen = Seen(held_to_show([DATA[0], *quotes], "part"))

        seen.add(T1 + "\n1 200 mètres nagés")

        assert (seen.documents_whole, seen.documents_in_part) == ((0,), ())
        assert seen.documents_absent == 1

    def test_a_document_no_item_of_which_is_kept_is_neither_shown_nor_absent(self) -> None:
        seen = Seen(held_to_show(DATA, "{period=Trimestre 1} {score}"))

        seen.add("16,28 14,50")

        assert (seen.documents_whole, seen.documents_in_part) == ((0,), ())
        assert seen.documents_absent == 0
