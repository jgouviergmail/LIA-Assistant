"""The person's own label a mail may be filed under (owner request 2026-12-12).

The sort is shown the labels the person made — Gmail's — or their folders — Outlook's,
iCloud's —, read once per run through the Tools' own reading (``workbench.mail_folders``), and
answers the one a mail belongs under, or none. The rule keeps that answer only when it is one of
them, folded the same (case and spaces), and not already on the mail: a model never invents a
label, and a label the mail already wears is no proposal. What is kept is the person's own
spelling and the reference the Tools' door takes (a Gmail label's id, a folder's path).

The panel offers it as the person's gesture through the Tools' door (ADR-369): never applied
by LIA by itself. A label put on the mail by LIA's hand — the panel, the mailbox, the assistant
— settles the proposal (``shared.inbox_moves``).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from src.core.constants import MAIL_ANALYSIS_LABELS_MAX
from src.domains.connectors.models import ConnectorType
from src.domains.workbench.schemas.mail import MailFolder

#: How a provider files a mail: Gmail puts a label on it, the others move it into a folder.
LabelKind = Literal["label", "folder"]


@dataclass(frozen=True, slots=True)
class OwnLabel:
    """One label or folder of the person's own.

    Attributes:
        ref: What the Tools' door takes: a Gmail label's id, a folder's path.
        name: The name the person gave it.
    """

    ref: str
    name: str


@dataclass(frozen=True, slots=True)
class ChosenLabel:
    """The label proposed for one mail, as the panel offers it.

    Attributes:
        kind: A label put on the mail, or a folder it is moved into.
        ref: What the Tools' door takes.
        name: The person's own spelling.
    """

    kind: LabelKind
    ref: str
    name: str


def _folded(name: str) -> str:
    """A name as two spellings of one label compare: its case and its spaces aside."""
    return " ".join(name.split()).casefold()


@dataclass(frozen=True, slots=True)
class OwnLabels:
    """The person's own labels, as one run of the analysis read them.

    Attributes:
        kind: How this provider files a mail.
        entries: The labels, in the order the provider listed them, bounded.
        left_out: How many of theirs are past the bound, not listed: the sort is told so.
    """

    kind: LabelKind
    entries: tuple[OwnLabel, ...]
    left_out: int = 0

    def names(self) -> tuple[str, ...]:
        """The names the sort is shown, one per label."""
        return tuple(entry.name for entry in self.entries)

    def chosen(self, answer: str, *, applied: Collection[str]) -> ChosenLabel | None:
        """The label an answer names, when it is the person's and not on the mail yet.

        Args:
            answer: What the model answered, as it wrote it.
            applied: The references the mail already wears.

        Returns:
            The label, under the person's spelling; None when the answer names none of theirs,
            or one already on the mail.
        """
        wanted = _folded(answer)
        if not wanted:
            return None
        for entry in self.entries:
            if _folded(entry.name) == wanted:
                if entry.ref in applied:
                    return None
                return ChosenLabel(kind=self.kind, ref=entry.ref, name=entry.name)
        return None


#: A run that read no label — none made, a provider that would not say, a read that failed.
NO_LABELS: Final = OwnLabels(kind="label", entries=())


def label_kind_of(provider: ConnectorType) -> LabelKind:
    """How a provider files a mail: Gmail's labels, every other one's folders."""
    return "label" if provider is ConnectorType.GOOGLE_GMAIL else "folder"


def own_labels_of(folders: Sequence[MailFolder], *, kind: LabelKind) -> OwnLabels:
    """The person's own labels among the places the Tools read, bounded.

    Args:
        folders: The places the Tools' reading gave (``workbench.mail_folders.own_folders``).
        kind: How the provider files a mail.

    Returns:
        The named places of the person's own, the first ``MAIL_ANALYSIS_LABELS_MAX``, and how
        many past them were left out.
    """
    entries = [
        OwnLabel(ref=folder.id, name=folder.name.strip())
        for folder in folders
        if folder.kind == "user" and folder.name and folder.name.strip() and folder.id
    ]
    return OwnLabels(
        kind=kind,
        entries=tuple(entries[:MAIL_ANALYSIS_LABELS_MAX]),
        left_out=max(0, len(entries) - MAIL_ANALYSIS_LABELS_MAX),
    )


__all__ = [
    "NO_LABELS",
    "ChosenLabel",
    "LabelKind",
    "OwnLabel",
    "OwnLabels",
    "label_kind_of",
    "own_labels_of",
]
