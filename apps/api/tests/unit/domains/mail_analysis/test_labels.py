"""The label a mail may be filed under: one of the person's own, or none (owner request 2026-12-12).

What the rule refuses is what a model would otherwise get away with:

- **a label nobody made**: an answer that names no listed label is no proposal, however close;
- **a label the mail already wears**: proposing what is done is noise;
- **a system place**: the person's own labels and folders only, as the Tools apply them.

The model may answer a listed name in another case or with stray spaces: it is the same label,
kept under the spelling the person gave it, with the reference the Tools' door takes.
"""

from __future__ import annotations

import pytest

from src.core.constants import MAIL_ANALYSIS_LABELS_MAX
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.labels import (
    NO_LABELS,
    ChosenLabel,
    OwnLabel,
    label_kind_of,
    own_labels_of,
)
from src.domains.workbench.schemas.mail import MailFolder

pytestmark = pytest.mark.unit


def _folder(ref: str, name: str | None) -> MailFolder:
    return MailFolder(id=ref, kind="user", role=None, name=name)


def _system(ref: str) -> MailFolder:
    return MailFolder(id=ref, kind="system", role="inbox", name=None)


LABELS = own_labels_of(
    [_folder("Label_1", "Factures"), _folder("Label_2", "Voyages/2026")], kind="label"
)


class TestThePersonsOwnLabels:
    def test_the_persons_labels_are_listed_with_their_references(self) -> None:
        assert LABELS.entries == (
            OwnLabel(ref="Label_1", name="Factures"),
            OwnLabel(ref="Label_2", name="Voyages/2026"),
        )
        assert LABELS.names() == ("Factures", "Voyages/2026")

    def test_a_system_place_or_a_nameless_one_is_never_a_label(self) -> None:
        listed = own_labels_of(
            [_system("system:inbox"), _folder("Label_9", "  ")],
            kind="label",
        )

        assert listed.entries == ()

    def test_the_list_a_prompt_reads_is_bounded(self) -> None:
        many = [
            _folder(f"L{index}", f"Label {index}") for index in range(MAIL_ANALYSIS_LABELS_MAX + 5)
        ]

        listed = own_labels_of(many, kind="label")

        assert len(listed.entries) == MAIL_ANALYSIS_LABELS_MAX
        # The cut is counted, so the sort is told the list stops (ADR-185).
        assert listed.left_out == 5

    def test_a_list_within_the_bound_leaves_none_out(self) -> None:
        assert own_labels_of([_folder("L1", "Factures")], kind="label").left_out == 0

    def test_gmail_has_labels_and_the_others_folders(self) -> None:
        assert label_kind_of(ConnectorType.GOOGLE_GMAIL) == "label"
        assert label_kind_of(ConnectorType.MICROSOFT_OUTLOOK) == "folder"
        assert label_kind_of(ConnectorType.APPLE_EMAIL) == "folder"


class TestTheRuleKeepsOnlyAListedLabel:
    def test_a_listed_label_is_kept_with_its_reference(self) -> None:
        assert LABELS.chosen("Factures", applied=()) == ChosenLabel(
            kind="label", ref="Label_1", name="Factures"
        )

    @pytest.mark.parametrize("answer", ["factures", "  FACTURES ", "Factures\n"])
    def test_the_same_label_in_another_case_is_kept_as_the_person_spelled_it(
        self, answer: str
    ) -> None:
        chosen = LABELS.chosen(answer, applied=())

        assert chosen is not None and chosen.name == "Factures"

    @pytest.mark.parametrize("answer", ["", "Facture", "Impôts", "Voyages"])
    def test_a_label_nobody_made_is_no_proposal(self, answer: str) -> None:
        assert LABELS.chosen(answer, applied=()) is None

    def test_a_label_the_mail_already_wears_is_no_proposal(self) -> None:
        assert LABELS.chosen("Factures", applied=("Label_1",)) is None

    def test_no_labels_proposes_nothing(self) -> None:
        assert NO_LABELS.chosen("Factures", applied=()) is None
