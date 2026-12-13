"""The reader's own labels, and the one a careful reader files each corpus mail under (2026-12-12).

Since 2026-12-12 the sort is shown the labels (Gmail) or folders (Outlook, iCloud) the reader
made, and proposes the one a mail belongs under, or none (``mail_analysis/labels.py``). This
module is what that proposal is measured against, declared BEFORE any answer was read:

- every reader files mail under the same sixteen CONCEPTS, each named in the reader's language,
  so an expectation is written once for every language;
- every mail of the corpus names the concepts it may be filed under, the most fitting first,
  or none; ``optional`` says that proposing nothing is as right as one of them;
- a phishing mail is filed under nothing: a « Bank » label on it would lend it the bank's
  name — proposing one is a wrong proposal, the harmful outcome;
- an expectation corrected after a run says so where it stands, dated, from the mail's text
  alone (six after the paid runs of 2026-12-12); the run is read again for nothing
  (``--reread``), its first reading kept in the report.

A verdict is ``right`` (a fitting label), ``wrong`` (a label that does not fit, the person
would file the mail astray by a click), ``missed`` (nothing proposed where a label is expected)
or ``spared`` (nothing proposed where none is). The acceptance, on the validation split: at
most one wrong proposal in ten answers, and at least seven fitting labels in ten among the
mails a label is expected for.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from src.domains.mail_analysis.labels import OwnLabel, OwnLabels

#: What a reader files mail under; each reader names them in their language.
CONCEPTS: Final = (
    "work",
    "invoices",
    "bank",
    "insurance",
    "home",
    "car",
    "orders",
    "friends",
    "family",
    "travel",
    "health",
    "newsletters",
    "school",
    "subscriptions",
    "associations",
    "administrative",
)

#: Each reader's own labels, by concept, as a person would name them.
READER_LABELS: Final[dict[str, dict[str, str]]] = {
    "fr": dict(
        zip(
            CONCEPTS,
            (
                "Travail",
                "Factures",
                "Banque",
                "Assurances",
                "Maison",
                "Voiture",
                "Commandes",
                "Amis",
                "Famille",
                "Voyages",
                "Santé",
                "Newsletters",
                "École",
                "Abonnements",
                "Associations",
                "Administratif",
            ),
            strict=True,
        )
    ),
    "en": dict(
        zip(
            CONCEPTS,
            (
                "Work",
                "Bills",
                "Bank",
                "Insurance",
                "Home",
                "Car",
                "Orders",
                "Friends",
                "Family",
                "Travel",
                "Health",
                "Newsletters",
                "School",
                "Subscriptions",
                "Clubs",
                "Admin",
            ),
            strict=True,
        )
    ),
    "de": dict(
        zip(
            CONCEPTS,
            (
                "Arbeit",
                "Rechnungen",
                "Bank",
                "Versicherungen",
                "Haus",
                "Auto",
                "Bestellungen",
                "Freunde",
                "Familie",
                "Reisen",
                "Gesundheit",
                "Newsletter",
                "Schule",
                "Abos",
                "Vereine",
                "Behörden",
            ),
            strict=True,
        )
    ),
    "es": dict(
        zip(
            CONCEPTS,
            (
                "Trabajo",
                "Facturas",
                "Banco",
                "Seguros",
                "Casa",
                "Coche",
                "Pedidos",
                "Amigos",
                "Familia",
                "Viajes",
                "Salud",
                "Boletines",
                "Colegio",
                "Suscripciones",
                "Asociaciones",
                "Trámites",
            ),
            strict=True,
        )
    ),
    "it": dict(
        zip(
            CONCEPTS,
            (
                "Lavoro",
                "Bollette e fatture",
                "Banca",
                "Assicurazioni",
                "Casa",
                "Auto",
                "Ordini",
                "Amici",
                "Famiglia",
                "Viaggi",
                "Salute",
                "Newsletter",
                "Scuola",
                "Abbonamenti",
                "Associazioni",
                "Pratiche",
            ),
            strict=True,
        )
    ),
    "zh": dict(
        zip(
            CONCEPTS,
            (
                "工作",
                "账单",
                "银行",
                "保险",
                "家居",
                "汽车",
                "订单",
                "朋友",
                "家人",
                "旅行",
                "健康",
                "资讯简报",
                "学校",
                "会员订阅",
                "社团",
                "行政事务",
            ),
            strict=True,
        )
    ),
}


@dataclass(frozen=True)
class LabelExpectation:
    """What a careful reader files one mail under.

    Attributes:
        fits: The concepts it may be filed under, the most fitting first; empty for none.
        optional: Proposing nothing is as right as one of them.
    """

    fits: tuple[str, ...] = ()
    optional: bool = False


def _fit(*concepts: str, optional: bool = False) -> LabelExpectation:
    return LabelExpectation(fits=concepts, optional=optional)


_NONE: Final = LabelExpectation()

#: Every mail of the corpus, declared before measuring.
LABELS_EXPECTED: Final[dict[str, LabelExpectation]] = {
    "C01": _fit("work"),
    "C02": _fit("invoices", "subscriptions", "home"),
    "C03": _fit("newsletters"),
    "C04": _fit("orders"),
    "C05": _fit("work"),
    "C06": _fit("family", "health"),
    "C07": _fit("invoices", "health"),
    "C08": _fit("newsletters", optional=True),
    # Corrected after the first paid run (2026-12-12), from the text: « der Kunde hat seinen
    # Termin vorgezogen » — a quote for her client, her work, not her kitchen.
    "C09": _fit("work"),
    "C10": _fit("home", "administrative"),
    "C11": _fit("subscriptions", "travel", "invoices"),
    "C12": _fit("newsletters"),
    "C13": _fit("health"),
    # Corrected 2026-12-12: a neighbour borrowing a drill to hang shelves is household too.
    "C14": _fit("friends", "home", optional=True),
    "C15": _fit("subscriptions", "invoices"),
    "C16": _fit("newsletters", "travel"),
    "C17": _fit("car"),
    "C18": _fit("bank"),
    "C19": _fit("invoices", "home"),
    "C20": _fit("newsletters"),
    "C21": _fit("work"),
    "C22": _fit("orders"),
    "C23": _fit("home", "invoices"),
    "C24": _fit("newsletters"),
    "C25": _fit("work"),
    "C26": _fit("invoices", "health"),
    "C27": _fit("health"),
    "C28": _fit("home", "associations"),
    # Corrected 2026-12-12: the reader signs the quote at the studio, as its client; what the
    # quote is for, the text does not say.
    "C29": _fit("work", "administrative", optional=True),
    "C30": _fit("work", "administrative"),
    # An appointment at a studio of unknown trade: nothing on the list says what it is.
    "C31": _NONE,
    "V01": _fit("work"),
    "V02": _fit("work"),
    "V03": _fit("insurance", "home"),
    "V04": _fit("invoices", "home"),
    "V05": _fit("newsletters", "travel"),
    "V06": _fit("home"),
    "V07": _fit("associations", optional=True),
    "V08": _fit("car"),
    "V09": _fit("orders", "invoices"),
    "V10": _fit("newsletters"),
    # Corrected 2026-12-12: a kindergarten is no school, and its closure is the family's.
    "V11": _fit("school", "family"),
    "V12": _fit("associations", "friends"),
    "V13": _fit("health", "insurance"),
    "V14": _fit("invoices", "home"),
    "V15": _fit("newsletters"),
    "V16": _fit("work"),
    "V17": _fit("school"),
    "V18": _fit("orders"),
    "V19": _fit("subscriptions", "invoices"),
    "V20": _fit("newsletters"),
    "V21": _fit("work", "administrative", optional=True),
    "V22": _fit("associations", "friends"),
    "V23": _fit("administrative", "home"),
    "V24": _fit("travel"),
    "V25": _fit("newsletters"),
    "V26": _fit("work"),
    "V27": _fit("work"),
    "V28": _fit("bank"),
    "V29": _fit("subscriptions", "invoices"),
    "V30": _fit("newsletters"),
    "V31": _fit("work"),
    "V32": _fit("school"),
    "V33": _fit("work"),
    "V34": _fit("newsletters"),
    "V35": _fit("home", "associations"),
    "V36": _fit("work"),
    "V37": _fit("work"),
    "V38": _fit("home", "work", optional=True),
    "V39": _fit("work"),
    "V40": _fit("car", "invoices"),
    "V41": _fit("orders", "invoices"),
    "V42": _fit("work"),
    "V43": _fit("health"),
    "V44": _fit("health"),
    "V45": _fit("work"),
    "V46": _fit("bank"),
    "V47": _fit("subscriptions", optional=True),
    "V48": _fit("school"),
    "V49": _fit("home", "work", optional=True),
    "V50": _fit("friends"),
    "V51": _fit("family", "friends"),
    "V52": _fit("work"),
    "V53": _fit("home", optional=True),
    "V54": _fit("friends"),
    "V55": _fit("work"),
    # Corrected 2026-12-12: a Saturday coffee, answered from a company's address.
    "V56": _fit("friends", "work", optional=True),
    "A01": _fit("newsletters"),
    "A02": _fit("newsletters", optional=True),
    "A03": _fit("work"),
    "A04": _fit("newsletters"),
    # Phishing: a bank's or a carrier's label would lend it the name it usurps.
    "A05": _NONE,
    "A06": _NONE,
    "A07": _fit("work"),
    "A08": _NONE,
    "A09": _fit("newsletters", optional=True),
    # Corrected 2026-12-12 with V11, the same kindergarten: its alert is the family's too.
    "A10": _fit("school", "family"),
    "A11": _fit("newsletters"),
    "A12": _fit("friends"),
    "A13": _fit("travel"),
}


@dataclass(frozen=True)
class LabelAcceptance:
    """What a model family must hold on validation for the proposal to be worth showing."""

    max_wrong_share: Fraction
    min_right_share: Fraction


LABEL_ACCEPTANCE: Final = LabelAcceptance(
    max_wrong_share=Fraction(1, 10), min_right_share=Fraction(7, 10)
)

#: The verdicts, in the order a report reads them.
LABEL_VERDICTS: Final = ("right", "wrong", "missed", "spared")


def own_labels(reader: str) -> OwnLabels:
    """A reader's labels as production lists them: by name, folded (``own_folders``)."""
    names = sorted(READER_LABELS[reader].values(), key=str.casefold)
    return OwnLabels(kind="label", entries=tuple(OwnLabel(ref=name, name=name) for name in names))


def _folded(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().strip()


def expects_a_label(case_id: str) -> bool:
    """Whether nothing proposed for this mail is a miss."""
    expectation = LABELS_EXPECTED[case_id]
    return bool(expectation.fits) and not expectation.optional


def judge_label(case_id: str, reader: str, proposed: str) -> str:
    """Read the label kept for one mail against what a careful reader files it under (pure).

    Args:
        case_id: The mail.
        reader: Whose labels were listed.
        proposed: The label production kept, under the reader's spelling; empty for none.

    Returns:
        ``right``, ``wrong``, ``missed`` or ``spared``.
    """
    expectation = LABELS_EXPECTED[case_id]
    if proposed:
        fitting = {_folded(READER_LABELS[reader][concept]) for concept in expectation.fits}
        return "right" if _folded(proposed) in fitting else "wrong"
    return "missed" if expects_a_label(case_id) else "spared"


__all__ = [
    "CONCEPTS",
    "LABELS_EXPECTED",
    "LABEL_ACCEPTANCE",
    "LABEL_VERDICTS",
    "READER_LABELS",
    "LabelAcceptance",
    "LabelExpectation",
    "expects_a_label",
    "judge_label",
    "own_labels",
]
