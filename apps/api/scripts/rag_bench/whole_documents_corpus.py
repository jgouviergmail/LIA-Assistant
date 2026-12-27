"""A fictional corpus whose content is known by construction, and the oracles that read it.

The whole-documents bench (plan ``docs/superpowers/plans/2026-12-23-documents-entiers-plan.md``)
proves what LIA does with a request about EVERYTHING a set of documents holds: which documents
it works from, and what its answer or its page shows of them. Real documents give no exact
truth, so the corpus is written here, nobody's data: quarterly assessment sheets of two members
of one club (one template, three layouts over three seasons, file names that do not tell the
two apart), invoices of two suppliers, minutes of a board in prose, long account statements,
three quotes, and unrelated single documents.

Every document carries the records and remarks it holds, exactly as its text writes them. The
oracles compare VALUES, never characters: ``14,50`` shown as ``14.5`` is shown, numbers a
script writes side by side are read one by one, a remark is shown when it is there whatever
the spacing, and a sentence restated in other words is recognised by the words only it holds.
A document is told from the others by what it ALONE writes (``own_numbers``,
``distinctive_words``): the figures of the sheets are drawn so that no two sheets share one.
"""

from __future__ import annotations

import random
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import cache
from typing import Final

#: A number as a document, an answer or a page writes it.
NUMBER: Final = re.compile(r"(?<![0-9A-Za-z])\d+(?:[.,]\d+)*(?![0-9A-Za-z])")
#: The separator of a number grouped by thousands (« 4 523,17 »).
_GROUPING: Final = re.compile(r"(?<=\d)[ \u202f\u00a0](?=\d{3}(?!\d))")
#: A number grouped by a sign, and that sign: « 4.523,17 », then « 4,523.17 ».
_GROUPED: Final = (
    (re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?"), "."),
    (re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"), ","),
)
#: One number with at most one decimal sign, a dot, then a comma.
_DOT_DECIMAL: Final = re.compile(r"\d+(?:\.\d+)?")
_COMMA_DECIMAL: Final = re.compile(r"\d+(?:,\d+)?")
#: A word, and the length from which it says something of its text (articles are shorter).
_WORD: Final = re.compile(r"[^\W\d_]+")
_WORD_MIN_CHARS: Final = 4
#: A value this long is a text: it is looked for whole, its closing punctuation apart.
TEXT_MIN_CHARS: Final = 44
_CLOSING: Final = " .!?…"
#: Coprime with the number of remark wordings: numbering by it never repeats a wording.
_REMARK_STRIDE: Final = 37
#: Where the committees' remarks are numbered from, past every discipline's.
_COMMITTEE_OFFSET: Final = 300
#: The figures of a sheet's row, in the order a record holds them, and its two general ones.
_ROW_FIGURES: Final = ("score", "group_average", "lowest", "highest")
_GENERAL_FIGURES: Final = ("general", "group_general")
#: Where each figure of a sheet is drawn, in hundredths of a point out of twenty.
_FIGURE_RANGES: Final[Mapping[str, tuple[int, int]]] = {
    "score": (750, 1850),
    "group_average": (950, 1450),
    "lowest": (250, 800),
    "highest": (1600, 1975),
    "general": (1050, 1650),
    "group_general": (1050, 1350),
}
_FIGURES_SEED: Final = 1000

SEASONS: Final = ("2023-2024", "2024-2025", "2025-2026")
QUARTERS: Final = ("1er trimestre", "2e trimestre", "3e trimestre")
DISCIPLINES: Final = (
    ("Nage libre", "M. Roche"),
    ("Dos crawlé", "Mme Perrin"),
    ("Brasse", "M. Aubry"),
    ("Papillon", "Mme Keller"),
    ("Quatre nages", "M. Navarro"),
    ("Plongeons et départs", "Mme Fabre"),
    ("Virages", "M. Colin"),
    ("Endurance", "Mme Giraud"),
    ("Sauvetage", "M. Besson"),
    ("Préparation physique", "Mme Marchal"),
)
#: member key -> (name, birth date, the group of each season).
MEMBERS: Final[Mapping[str, tuple[str, str, tuple[str, str, str]]]] = {
    "A": ("Camille Vasseur", "14/03/2012", ("Groupe Avenirs", "Groupe Jeunes", "Groupe Juniors")),
    "B": ("Léonie Vasseur", "02/11/2010", ("Groupe Jeunes", "Groupe Juniors", "Groupe Espoirs")),
}
_OPENERS: Final = (
    "Trimestre sérieux",
    "Bon trimestre",
    "Ensemble satisfaisant",
    "Résultats encourageants",
    "Travail régulier",
    "Trimestre en demi-teinte",
    "Progrès nets",
    "Bilan correct",
    "Investissement solide",
    "Période studieuse",
)
_MIDDLES: Final = (
    "la technique de bras progresse",
    "les séances sont suivies avec assiduité",
    "les départs gagnent en explosivité",
    "le souffle tient mieux sur la distance",
    "l'attention aux consignes reste inégale",
    "les éducatifs sont réalisés avec soin",
    "la coulée demande encore du travail",
    "le rythme de nage est mieux construit",
)
_CLOSERS: Final = (
    "il faut maintenir cet effort jusqu'en juin",
    "attention toutefois aux oublis de matériel",
    "un travail de gainage à la maison serait utile",
    "la confiance doit maintenant s'installer",
    "le rythme peut encore être accéléré",
    "les bases sont désormais bien assises",
    "quelques bavardages restent à corriger",
    "continuez dans cette voie avec rigueur",
)
_PARTS: Final = (
    "Plaquettes de frein avant",
    "Disques de frein",
    "Filtre à huile",
    "Huile moteur 5W30 (litre)",
    "Bougies d'allumage",
    "Courroie de distribution",
    "Balais d'essuie-glace",
    "Liquide de refroidissement",
    "Main-d'œuvre atelier (heure)",
    "Contrôle de géométrie",
    "Batterie 70 Ah",
    "Pneu 205/55 R16",
)
_PEOPLE: Final = ("Mme Arnaud", "M. Teixeira", "Mme Okafor", "M. Lemoine", "Mme Schmitt")
_ACTIONS: Final = (
    "de renouveler l'adhésion à la fédération départementale",
    "d'acheter douze tapis de sol pour la salle polyvalente",
    "de plafonner la cotisation des vétérans à 85 euros",
    "d'organiser une journée portes ouvertes au gymnase",
    "de confier l'entretien des vestiaires à une entreprise locale",
    "de demander une subvention de fonctionnement à la mairie",
    "de reporter la sortie de printemps à cause des travaux",
    "d'ouvrir un créneau supplémentaire le jeudi soir",
    "de remplacer le chauffe-eau du local associatif",
    "de publier le calendrier des stages sur le site",
    "d'inscrire deux encadrants à la formation aux premiers secours",
    "de louer un minibus pour le déplacement à Annecy",
    "de reconduire le contrat d'assurance des locaux pour un an",
    "de créer une commission chargée des animations d'été",
    "d'avancer l'assemblée générale au premier samedi de juin",
    "de proposer un tarif réduit aux familles de trois adhérents",
    "de faire vérifier les extincteurs du gymnase avant la rentrée",
    "de renouveler le stock de bonnets et de planches du club",
    "d'ouvrir les inscriptions en ligne dès la mi-août",
    "de remercier par courrier les bénévoles de la fête annuelle",
    "de commander de nouvelles armoires pour le local matériel",
    "de fixer à dix-huit le nombre maximal de nageurs par ligne",
    "de diffuser chaque mois une gazette numérique aux adhérents",
    "de solliciter un devis pour la sonorisation du bassin",
)
_MEETING_MONTHS: Final = (1, 2, 4, 5, 9, 11)
#: Each meeting takes its decisions in turn from the list: none is decided twice.
_DECISIONS_PER_MEETING: Final = 4
_LABELS: Final = (
    "PRLV ÉLECTRICITÉ",
    "CB SUPERMARCHÉ DU CENTRE",
    "VIR SALAIRE",
    "CB STATION SERVICE",
    "PRLV ASSURANCE HABITATION",
    "CB PHARMACIE DES HALLES",
    "RETRAIT DAB",
    "VIR LOYER",
    "CB LIBRAIRIE",
    "PRLV TÉLÉPHONIE",
    "CB BOULANGERIE",
    "REMISE CHÈQUE",
)
_ROOF_LINES: Final = (
    "Dépose des tuiles existantes",
    "Écran sous toiture",
    "Liteaux et contre-liteaux",
    "Tuiles terre cuite",
    "Zinguerie et gouttières",
    "Échafaudage",
    "Évacuation des gravats",
)
_ROOFERS: Final = (
    ("Toitures Morel", "Devis_Morel.txt"),
    ("Couverture Dubreuil", "devis toiture 2.txt"),
    ("Charpentes du Val", "D-2025-58.txt"),
)
#: key -> (file name, space, text): documents no request is about, beside the families.
_SINGLES: Final[Mapping[str, tuple[str, str, str]]] = {
    "letter": (
        "Courrier_club.txt",
        "Club de natation",
        "Madame, Monsieur, nous vous informons que la réunion d'information du club nautique "
        "des Trois Vallées aura lieu le jeudi 14 novembre à 18 h dans le hall de la piscine.",
    ),
    "course": (
        "Avis_stage_T1.txt",
        "Club de natation",
        "Avis d'échéance du stage de perfectionnement du club nautique des Trois Vallées pour "
        "Léonie Vasseur : quatre séances par semaine, montant du trimestre 186,40 euros, à "
        "régler avant le 15 octobre.",
    ),
    "licence": (
        "Licence_natation.txt",
        "Club de natation",
        "Licence de natation de la saison 2024-2025 pour Camille Vasseur : certificat médical "
        "fourni, cotisation réglée, brevet de cinquante mètres obtenu en juin.",
    ),
    "outing": (
        "Autorisation_deplacement.txt",
        "Club de natation",
        "Autorisation de déplacement : le groupe Jeunes participera à la rencontre amicale "
        "de Valence le 3 avril, départ à 8 h 30, pique-nique à prévoir par les familles.",
    ),
    "facade": (
        "Devis_ravalement.txt",
        "Comptabilité",
        "Devis de ravalement de façade pour la Société Horizon Transports : nettoyage, "
        "reprise des enduits, peinture, 9 600,00 euros hors taxes, validité trois mois.",
    ),
    "rules": (
        "Reglement_interieur.txt",
        "Association",
        "Règlement intérieur de l'association sportive des Trois Vallées : les adhérents "
        "respectent les horaires des créneaux, le matériel est rangé après chaque séance.",
    ),
}


@dataclass(frozen=True)
class FictionalDocument:
    """One document of the corpus, with what it holds.

    Attributes:
        key: Stable identity within the corpus (``sheet-A-0-2``).
        filename: The name a person's file would have.
        family: ``sheet``, ``invoice``, ``minutes``, ``statement``, ``quote`` or ``other``.
        owner: Whom or what the document is about within its family (a member, a supplier).
        space: The knowledge space it is filed in.
        text: Its whole text, as a reading of the file gives it.
        records: Its records, every value exactly as the text writes it.
        remarks: Its sentences that belong to no record, as the text writes them.
        identity: What the document is (whom, which period), as the text writes it.
    """

    key: str
    filename: str
    family: str
    owner: str
    space: str
    text: str
    records: tuple[Mapping[str, str], ...]
    remarks: tuple[str, ...]
    identity: Mapping[str, str]


#: The family of a request no document of the corpus has anything to do with.
NO_FAMILY: Final = ""


@dataclass(frozen=True)
class BenchRequest:
    """One request of the bench, and what it is about.

    Attributes:
        key: Its name in the bench.
        words: What the person writes.
        family: The family of documents it is about; ``NO_FAMILY`` for a request that
            needs none, played to see that none is drawn into it.
        owner: The owner, within the family, it is about.
        subject: The one record subject it asks for; None for all of them.
        fields: The record fields its answer needs; None for all of them.
        document_key: The one document it is about; None for the owner's whole family.
    """

    key: str
    words: str
    family: str
    owner: str
    subject: str | None = None
    fields: tuple[str, ...] | None = None
    document_key: str | None = None


@dataclass(frozen=True)
class Expected:
    """What an answer or a page must show.

    Attributes:
        numbers: The numbers, each in its canonical spelling (``canonical_number``).
        texts: Each long text, folded (``flat``), its closing punctuation apart.
    """

    numbers: frozenset[str]
    texts: tuple[str, ...]


@dataclass(frozen=True)
class Shown:
    """How much of an expectation a text shows.

    Attributes:
        numbers: Expected numbers the text writes.
        texts: Expected texts the text holds.
    """

    numbers: int
    texts: int


@dataclass(frozen=True)
class RecordJudgement:
    """How an extraction holds a document's records.

    Attributes:
        whole: Truth records an extracted record holds with every value.
        partial: Truth records an extracted record holds with half its values or more.
        unmatched: Extracted records that hold no truth record.
        total: Truth records.
    """

    whole: int
    partial: int
    unmatched: int
    total: int


REQUESTS: Final[Mapping[str, BenchRequest]] = {
    request.key: request
    for request in (
        BenchRequest(
            key="sheets",
            words=(
                "crée une page HTML qui présente de manière claire et lisible l'évolution "
                "chronologique de toutes les notes et appréciations de Camille pour toutes "
                "les saisons"
            ),
            family="sheet",
            owner="A",
            fields=("discipline", "score", "remark"),
        ),
        BenchRequest(
            key="one_discipline",
            words=(
                "fais-moi un tableau de toutes les notes de dos crawlé de Camille, trimestre "
                "par trimestre, avec la moyenne du groupe à côté"
            ),
            family="sheet",
            owner="A",
            subject="Dos crawlé",
            fields=("score", "group_average"),
        ),
        BenchRequest(
            key="invoices",
            words=(
                "récapitule dans une page toutes les lignes facturées par l'Atelier Mécanique "
                "Brun en 2025, avec le total de chaque mois"
            ),
            family="invoice",
            owner="X",
        ),
        BenchRequest(
            key="minutes",
            words=(
                "liste toutes les décisions prises par le bureau de l'association sportive en "
                "2025, avec le responsable et l'échéance de chacune"
            ),
            family="minutes",
            owner="board",
        ),
        BenchRequest(
            key="statements",
            words=(
                "fais une page avec tous les mouvements du compte courant du premier trimestre "
                "2025, que je puisse filtrer par libellé"
            ),
            family="statement",
            owner="account",
        ),
        BenchRequest(
            key="compare",
            words="compare mes trois devis de toiture point par point",
            family="quote",
            owner="roof",
        ),
        BenchRequest(
            key="whole_one",
            words="résume en entier le compte rendu de la réunion du bureau de mai 2025",
            family="minutes",
            owner="board",
            document_key="minutes-3",
        ),
        BenchRequest(
            key="game",
            words="crée une page avec un jeu de morpion pour deux joueurs",
            family=NO_FAMILY,
            owner="",
        ),
        BenchRequest(
            key="shopping",
            words="fais-moi un document Word avec une liste de courses pour une raclette à six",
            family=NO_FAMILY,
            owner="",
        ),
    )
}


def _fr(value: float) -> str:
    """A figure as a French document writes it: two decimals, a comma."""
    return f"{value:.2f}".replace(".", ",")


def _wording(number: int) -> tuple[str, str, str]:
    """The opener, the middle and the closer of remark ``number``: no two numbers share all three.

    A remark tells its document from every other one, so each must be unique in the corpus:
    the stride is coprime with the number of combinations, which makes the walk injective.
    """
    combinations = len(_OPENERS) * len(_MIDDLES) * len(_CLOSERS)
    combination = (number * _REMARK_STRIDE) % combinations
    opener, rest = combination % len(_OPENERS), combination // len(_OPENERS)
    return _OPENERS[opener], _MIDDLES[rest % len(_MIDDLES)], _CLOSERS[rest // len(_MIDDLES)]


def _remark(number: int, about: str) -> str:
    opener, middle, closer = _wording(number)
    return f"{opener} en {about} : {middle}, {closer}."


@cache
def _sheet_figures() -> Mapping[tuple[int, int, str], str]:
    """Every figure of every sheet, by (sheet, row, kind): no two sheets write the same one.

    A figure tells its sheet from every other one only if no other sheet writes it, so the
    draw is made once for all the sheets and a value already taken is drawn again. No figure
    is a whole number either: a sheet writes those everywhere (a rank, a day, a count).
    """
    rng = random.Random(_FIGURES_SEED)
    taken: set[int] = set()
    figures: dict[tuple[int, int, str], str] = {}
    for number in range(len(MEMBERS) * len(SEASONS) * len(QUARTERS)):
        for row in range(len(DISCIPLINES) + 1):
            kinds = _ROW_FIGURES if row < len(DISCIPLINES) else _GENERAL_FIGURES
            for kind in kinds:
                low, high = _FIGURE_RANGES[kind]
                hundredths = rng.randint(low, high)
                while hundredths in taken or hundredths % 100 == 0:
                    hundredths = rng.randint(low, high)
                taken.add(hundredths)
                figures[number, row, kind] = f"{hundredths // 100},{hundredths % 100:02d}"
    return figures


def _sheet_body(layout: int, rows: Sequence[Mapping[str, str]]) -> list[str]:
    """The table of one sheet, in the layout its season uses."""
    if layout == 0:
        header = (
            "Épreuve | Entraîneur | Note du nageur | Moyenne du groupe | Min | Max | Appréciation"
        )
        return [header] + [
            f"{r['discipline']} | {r['coach']} | {r['score']} | {r['group_average']} | "
            f"{r['lowest']} | {r['highest']} | {r['remark']}"
            for r in rows
        ]
    if layout == 1:
        return [
            line
            for r in rows
            for line in (
                f"{r['discipline']} ({r['coach']})",
                f"Note du nageur : {r['score']}    Moyenne du groupe : {r['group_average']}",
                f"Note la plus basse : {r['lowest']}    Note la plus haute : {r['highest']}",
                f"Appréciation : {r['remark']}",
            )
        ]
    header = "Épreuve / Entraîneur / Coef. / Rang / Groupe (moy. - min - max) / Nageur"
    return [header] + [
        line
        for r in rows
        for line in (
            f"{r['discipline']} / {r['coach']} / {r['coefficient']} / {r['rank']} / "
            f"{r['group_average']} - {r['lowest']} - {r['highest']} / {r['score']}",
            f"    > {r['remark']}",
        )
    ]


def sheet(member: str, season: int, quarter: int) -> FictionalDocument:
    """One quarterly assessment sheet of a member; the season decides the layout.

    Args:
        member: ``A`` or ``B``.
        season: 0 to 2; also the layout (one line per row, a block per row, columns reordered).
        quarter: 0 to 2.

    Returns:
        The sheet, its ten records and its committee's remark.
    """
    name, born, groups = MEMBERS[member]
    rng = random.Random(1000 * (1 if member == "A" else 2) + 10 * season + quarter)
    # The sheet's number in the corpus: every remark is numbered from it, so none repeats.
    number = (
        list(MEMBERS).index(member) * len(SEASONS) * len(QUARTERS)
        + season * len(QUARTERS)
        + quarter
    )
    figures = _sheet_figures()
    rows: list[dict[str, str]] = []
    for position, (discipline, coach) in enumerate(DISCIPLINES):
        row = {
            "discipline": discipline.upper() if season == 1 else discipline,
            "coach": coach,
            **{kind: figures[number, position, kind] for kind in _ROW_FIGURES},
            "remark": _remark(number * len(DISCIPLINES) + position, discipline.lower()),
        }
        extra = {"coefficient": str(rng.choice((1, 2, 3, 4))), "rank": str(rng.randint(1, 27))}
        rows.append({**row, **extra} if season == 2 else row)
    general, group_general = (figures[number, len(DISCIPLINES), kind] for kind in _GENERAL_FIGURES)
    opener, middle, closer = _wording(_COMMITTEE_OFFSET + number)
    committee = (
        f"Comité technique du {QUARTERS[quarter]} : {opener.lower()} pour "
        f"{name.split()[0]}, {middle} ; {closer}."
    )
    absences, lates = rng.randint(0, 6), rng.randint(0, 3)
    edited = (
        f"{5 + quarter * 2:02d}/{(12, 3, 6)[quarter]:02d}/{2023 + season + (1 if quarter else 0)}"
    )
    lines = [
        "Club nautique des Trois Vallées",
        "4 allée des Saules - 38200 Vienne - Tél. 04 74 00 00 00",
        f"FICHE D'ÉVALUATION DU {QUARTERS[quarter].upper()} - Saison {SEASONS[season]}",
        f"Nageur : {name}          Groupe : {groups[season]}          Né(e) le {born}",
        "Responsable du groupe : Mme Lambert",
        *_sheet_body(season, rows),
        f"Note générale du nageur : {general} - Note générale du groupe : {group_general}",
        f"Absences : {absences} séances justifiées, 0 non justifiée - Retards : {lates}",
        f"Avis du comité technique : {committee}",
        "Légende : Moy. = moyenne sur 20 ; Min et Max = notes extrêmes du groupe sur la période.",
        f"Page 1/1 - Document édité le {edited}",
    ]
    suffix = "" if member == "A" else " (1)"
    return FictionalDocument(
        key=f"sheet-{member}-{season}-{quarter}",
        filename=f"Fiche_{SEASONS[season]}_T{quarter + 1}{suffix}.txt",
        family="sheet",
        owner=member,
        space="Club de natation",
        text="\n".join(lines),
        records=tuple(rows),
        remarks=(committee,),
        identity={
            "member": name,
            "group": groups[season],
            "season": SEASONS[season],
            "quarter": QUARTERS[quarter],
            "general_score": general,
        },
    )


def invoice(supplier: str, month: int) -> FictionalDocument:
    """One monthly invoice of a supplier (``X`` or ``Y``) to the same customer."""
    rng = random.Random(5000 + (0 if supplier == "X" else 500) + month)
    company = "Atelier Mécanique Brun" if supplier == "X" else "Garage du Parc"
    address = (
        "Zone artisanale des Érables - 38200 Vienne - SIRET 812 345 678 00012"
        if supplier == "X"
        else "8 avenue du Parc - 38200 Vienne - SIRET 790 111 222 00035"
    )
    number = f"{'AMB' if supplier == 'X' else 'GP'}-2025-{100 + month * 7}"
    date = f"{rng.randint(2, 27):02d}/{month:02d}/2025"
    lines: list[dict[str, str]] = []
    total = 0.0
    for part in rng.sample(_PARTS, rng.randint(4, 7)):
        quantity = rng.randint(1, 4)
        unit = round(rng.uniform(8.5, 189.0), 2)
        amount = round(quantity * unit, 2)
        total += amount
        lines.append(
            {
                "designation": part,
                "quantity": str(quantity),
                "unit_price": _fr(unit),
                "line_total": _fr(amount),
            }
        )
    vat = round(total * 0.2, 2)
    text = [
        company,
        address,
        f"FACTURE N° {number} du {date}",
        "Client : Société Horizon Transports - 3 quai du Rhône - 69002 Lyon",
        "Véhicule : utilitaire immatriculé AB-123-CD",
        "Désignation | Qté | PU HT | Total HT",
        *[
            f"{line['designation']} | {line['quantity']} | {line['unit_price']} | {line['line_total']}"
            for line in lines
        ],
        f"Total HT : {_fr(total)}",
        f"TVA 20 % : {_fr(vat)}",
        f"Total TTC : {_fr(total + vat)}",
        (
            "Règlement à 30 jours fin de mois. Pénalités de retard : trois fois le taux d'intérêt "
            "légal. Indemnité forfaitaire de recouvrement : 40 euros."
        ),
    ]
    filename = f"Facture_2025-{month:02d}.txt" if supplier == "X" else f"F-2025-{113 + month}.txt"
    return FictionalDocument(
        key=f"invoice-{supplier}-{month}",
        filename=filename,
        family="invoice",
        owner=supplier,
        space="Comptabilité",
        text="\n".join(text),
        records=tuple(lines),
        remarks=(),
        identity={
            "supplier": company,
            "number": number,
            "date": date,
            "total_ttc": _fr(total + vat),
        },
    )


def minutes(index: int) -> FictionalDocument:
    """The minutes of one board meeting, in prose: its decisions are sentences."""
    rng = random.Random(7000 + index)
    date = f"{rng.randint(3, 26):02d}/{_MEETING_MONTHS[index]:02d}/2025"
    decisions = [
        {
            "decision": f"Le bureau décide {action}.",
            "responsible": rng.choice(_PEOPLE),
            "due_date": f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/2025",
        }
        for action in _ACTIONS[index * _DECISIONS_PER_MEETING :][:_DECISIONS_PER_MEETING]
    ]
    text = [
        "Association sportive des Trois Vallées",
        f"Compte rendu de la réunion du bureau du {date}",
        f"Présents : {', '.join(rng.sample(_PEOPLE, 4))}. Excusé : {rng.choice(_PEOPLE)}.",
        (
            "La séance est ouverte à 19 h 30 dans la salle de réunion du gymnase. Le compte rendu "
            "de la réunion précédente est approuvé sans modification."
        ),
        (
            "Le trésorier présente la situation des comptes et rappelle que les adhésions de la "
            "saison ne sont pas encore toutes encaissées."
        ),
    ]
    for decision in decisions:
        text.append(
            f"{decision['decision']} Responsable : {decision['responsible']}. "
            f"Échéance : {decision['due_date']}."
        )
        text.append(
            "Un échange a lieu sur les modalités pratiques, sans autre décision sur ce point."
        )
    text.append(
        "L'ordre du jour étant épuisé, la séance est levée à 21 h 15. Prochaine réunion fixée "
        "par courriel."
    )
    return FictionalDocument(
        key=f"minutes-{index}",
        filename=f"CR_bureau_{date[6:]}-{date[3:5]}.txt",
        family="minutes",
        owner="board",
        space="Association",
        text="\n".join(text),
        records=tuple(decisions),
        remarks=(),
        identity={"meeting_date": date},
    )


def statement(month: int, movements: int = 90) -> FictionalDocument:
    """One monthly account statement: a long document, one movement per line."""
    rng = random.Random(9000 + month)
    balance = round(rng.uniform(1200, 2600), 2)
    records: list[dict[str, str]] = []
    for position in range(movements):
        day = 1 + position * 27 // movements
        label = f"{rng.choice(_LABELS)} {rng.randint(1000, 9999)}"
        amount = round(rng.uniform(3.5, 480.0), 2)
        credit = label.startswith(("VIR SALAIRE", "REMISE"))
        balance = round(balance + amount if credit else balance - amount, 2)
        records.append(
            {
                "date": f"{day:02d}/{month:02d}/2025",
                "label": label,
                "debit": "" if credit else _fr(amount),
                "credit": _fr(amount) if credit else "",
                "balance": _fr(balance),
            }
        )
    text = [
        "Banque des Deux Rives - Agence Centre",
        f"RELEVÉ DE COMPTE N° {month:02d}/2025 - Compte courant 00012345678",
        "Titulaire : Société Horizon Transports",
        "Date | Libellé | Débit | Crédit | Solde",
        *[
            f"{r['date']} | {r['label']} | {r['debit']} | {r['credit']} | {r['balance']}"
            for r in records
        ],
        f"Nouveau solde au {28 if month == 2 else 30}/{month:02d}/2025 : {_fr(balance)}",
        (
            "Les opérations sont portées sous réserve de bonne fin. Toute réclamation doit parvenir "
            "à l'agence dans un délai de trente jours."
        ),
    ]
    return FictionalDocument(
        key=f"statement-{month}",
        filename=f"Releve_2025_{month:02d}.txt",
        family="statement",
        owner="account",
        space="Comptabilité",
        text="\n".join(text),
        records=tuple(records),
        remarks=(),
        identity={"month": f"{month:02d}/2025"},
    )


def quote(index: int) -> FictionalDocument:
    """One of three roofing quotes for the same work, by three companies."""
    rng = random.Random(11000 + index)
    company, filename = _ROOFERS[index]
    lines: list[dict[str, str]] = []
    total = 0.0
    for label in rng.sample(_ROOF_LINES, 5):
        amount = round(rng.uniform(450.0, 6200.0), 2)
        total += amount
        lines.append({"work": label, "amount_ht": _fr(amount)})
    weeks = rng.choice((3, 4, 6, 8))
    text = [
        company,
        f"DEVIS N° D-2025-{40 + index * 9} du {rng.randint(2, 27):02d}/10/2025",
        "Client : Société Horizon Transports - Réfection de la toiture du bâtiment B",
        "Poste | Montant HT",
        *[f"{line['work']} | {line['amount_ht']}" for line in lines],
        f"Total HT : {_fr(total)}",
        f"TVA 10 % : {_fr(round(total * 0.1, 2))}",
        f"Total TTC : {_fr(round(total * 1.1, 2))}",
        f"Délai de réalisation : {weeks} semaines à compter de la commande. Garantie décennale "
        "incluse. Devis valable trois mois.",
    ]
    return FictionalDocument(
        key=f"quote-{index}",
        filename=filename,
        family="quote",
        owner="roof",
        space="Comptabilité",
        text="\n".join(text),
        records=tuple(lines),
        remarks=(),
        identity={"company": company, "total_ht": _fr(total)},
    )


def singles() -> list[FictionalDocument]:
    """Documents no request is about, filed beside the families."""
    return [
        FictionalDocument(
            key=f"single-{key}",
            filename=filename,
            family="other",
            owner="other",
            space=space,
            text=text,
            records=(),
            remarks=(),
            identity={},
        )
        for key, (filename, space, text) in _SINGLES.items()
    ]


def corpus() -> list[FictionalDocument]:
    """The whole corpus, the same at every call."""
    sheets = [
        sheet(member, season, quarter)
        for member in MEMBERS
        for season in range(3)
        for quarter in range(3)
    ]
    invoices = [invoice("X", month) for month in range(1, 13)] + [
        invoice("Y", month) for month in range(2, 13, 2)
    ]
    rest = [minutes(index) for index in range(len(_MEETING_MONTHS))]
    rest += [statement(month) for month in (1, 2, 3)] + [
        quote(index) for index in range(len(_ROOFERS))
    ]
    return [*sheets, *invoices, *rest, *singles()]


# --------------------------------------------------------------------------- oracles


def canonical_number(written: str) -> str:
    """One spelling per value: the decimal sign, trailing and leading zeros set aside.

    Args:
        written: A number as a text writes it (``14,50``, ``07``, ``1.250,00``).

    Returns:
        ``14.5``, ``7``; a number with several separators is kept as written, dots for commas.
    """
    normal = written.replace(",", ".")
    if normal.count(".") > 1:
        return normal
    try:
        return format(Decimal(normal).normalize(), "f")
    except InvalidOperation:
        return normal


def _values(written: str) -> set[str]:
    """The values one unbroken run of digits and signs may write.

    A sign is a decimal mark, a thousands mark, or what separates numbers written side by
    side (``[16.28,12.92]`` in a page's script, ``23.12.2026``). A run that is both a grouped
    number and a list keeps both readings: a result is asked whether it holds a value, never
    what a run means. Side by side, a comma separates before a dot does, as in a script.
    """
    values = {
        canonical_number(written.replace(mark, ""))
        for grouped, mark in _GROUPED
        if grouped.fullmatch(written)
    }
    if written.count(",") + written.count(".") <= 1:
        return values | {canonical_number(written)}
    for separator, one in ((",", _DOT_DECIMAL), (".", _COMMA_DECIMAL)):
        parts = written.split(separator)
        if len(parts) > 1 and all(one.fullmatch(part) for part in parts):
            return values | {canonical_number(part) for part in parts}
    return values or {canonical_number(written)}


def numbers_of(text: str) -> set[str]:
    """Every number a text writes, by value.

    A number grouped by thousands (``4 523,17``, ``4.523,17``, ``4,523.17``) is read as the
    value it is, and numbers written side by side are read one by one.
    """
    joined = _GROUPING.sub("", text)
    return {
        value
        for source in (text, joined)
        for found in NUMBER.findall(source)
        for value in _values(found)
    }


def own_numbers(documents: Sequence[FictionalDocument]) -> dict[str, frozenset[str]]:
    """For each document, by key, the numbers no other document of the corpus writes.

    A value two documents write proves neither: only what one document alone holds says a
    result was built on it.
    """
    written = {document.key: numbers_of(document.text) for document in documents}
    holders = Counter(number for numbers in written.values() for number in numbers)
    return {
        key: frozenset(number for number in numbers if holders[number] == 1)
        for key, numbers in written.items()
    }


def flat(text: str) -> str:
    """A text folded for comparison: one space between words, lower case."""
    return " ".join(text.split()).lower()


def plain(text: str) -> str:
    """A text's letters and digits alone: accents, case, spacing and punctuation set aside."""
    folded = unicodedata.normalize("NFKD", text)
    return "".join(character for character in folded.lower() if character.isalnum())


def documents_of(
    request: BenchRequest, documents: Sequence[FictionalDocument]
) -> list[FictionalDocument]:
    """The documents a request is about."""
    return [
        document
        for document in documents
        if document.family == request.family
        and document.owner == request.owner
        and request.document_key in (None, document.key)
    ]


def _asked_values(request: BenchRequest, document: FictionalDocument) -> list[str]:
    """The values of a document a request's answer needs, as the document writes them."""
    subject = None if request.subject is None else plain(request.subject)
    values: list[str] = []
    for record in document.records:
        if subject is not None and subject not in {plain(value) for value in record.values()}:
            continue
        values += [
            value
            for field, value in record.items()
            if request.fields is None or field in request.fields
        ]
    if request.subject is None:
        values += document.remarks
    return values


def expected_by_document(
    request: BenchRequest, documents: Sequence[FictionalDocument]
) -> list[Expected]:
    """What a result must show of each document a request is about."""
    expected: list[Expected] = []
    for document in documents_of(request, documents):
        numbers: set[str] = set()
        texts: list[str] = []
        for value in _asked_values(request, document):
            numbers |= numbers_of(value)
            folded = flat(value)
            if len(folded) >= TEXT_MIN_CHARS:
                texts.append(folded.rstrip(_CLOSING))
        expected.append(Expected(frozenset(numbers), tuple(texts)))
    return expected


def expected_of(request: BenchRequest, documents: Sequence[FictionalDocument]) -> Expected:
    """What a result must show of every document a request is about, together."""
    parts = expected_by_document(request, documents)
    return Expected(
        frozenset(number for part in parts for number in part.numbers),
        tuple(text for part in parts for text in part.texts),
    )


def words_of(text: str) -> frozenset[str]:
    """The words of a text, accents and case set aside, the short ones left out."""
    folded = unicodedata.normalize("NFKD", text.lower())
    bare = "".join(character for character in folded if not unicodedata.combining(character))
    return frozenset(word for word in _WORD.findall(bare) if len(word) >= _WORD_MIN_CHARS)


def _long_texts(document: FictionalDocument) -> list[str]:
    """The long texts a document holds, each by the key an expectation looks for."""
    values = [str(value) for record in document.records for value in record.values()]
    folded = [flat(value) for value in [*values, *document.remarks]]
    return [text.rstrip(_CLOSING) for text in folded if len(text) >= TEXT_MIN_CHARS]


def distinctive_words(documents: Sequence[FictionalDocument]) -> dict[str, frozenset[str]]:
    """For each long text of the corpus, by its key, the words nothing else in it writes.

    A result may restate a text in its own words (a decision listed, a document summed up):
    the sentence is gone, the words that only this text holds, in only its document, remain.
    A text made of words others share has none, and is then shown only whole.
    """
    keys = {key for document in documents for key in _long_texts(document)}
    in_texts = Counter(word for key in keys for word in words_of(key))
    in_documents = Counter(word for document in documents for word in words_of(document.text))
    return {
        key: frozenset(
            word for word in words_of(key) if in_texts[word] == 1 and in_documents[word] == 1
        )
        for key in keys
    }


def restated(own: frozenset[str] | None, said: frozenset[str]) -> bool:
    """Whether a text's own words are there: two thirds of them, when it has two at least."""
    return own is not None and len(own) >= 2 and 3 * len(own & said) >= 2 * len(own)


def shown_in(
    text: str, expected: Expected, *, words: Mapping[str, frozenset[str]] | None = None
) -> Shown:
    """How much of an expectation a text shows: its numbers by value, its texts by their words.

    Args:
        text: The result read.
        expected: What it should show.
        words: The corpus's ``distinctive_words``; given, a text restated in other words is
            shown too. Without them only the text itself counts.

    Returns:
        The counts.
    """
    written = numbers_of(text)
    folded = flat(text)
    said = words_of(text) if words else frozenset()
    return Shown(
        numbers=len(expected.numbers & written),
        texts=sum(
            1 for key in expected.texts if key in folded or restated((words or {}).get(key), said)
        ),
    )


def judge_records(
    truth: Sequence[Mapping[str, str]], extracted: Sequence[Mapping[str, object]]
) -> RecordJudgement:
    """How an extraction holds a document's records, whatever its own field names.

    A truth record is held WHOLE when one extracted record carries every one of its values,
    in part when it carries half of them or more (two at least); an extracted record serves
    one truth record. Values are compared on their letters and digits (``plain``).

    Args:
        truth: The document's records, as its text writes them.
        extracted: The records an extraction returned.

    Returns:
        The counts.
    """
    held = [
        [plain(str(value)) for value in record.values() if value not in ("", None)]
        for record in extracted
    ]
    used: set[int] = set()
    whole = partial = 0
    for record in truth:
        wanted = [plain(value) for value in record.values() if value]
        best, best_at = 0, -1
        for index, values in enumerate(held):
            if index in used:
                continue
            hits = sum(
                1
                for want in wanted
                if any(want == value or (len(want) > 3 and want in value) for value in values)
            )
            if hits > best:
                best, best_at = hits, index
        if wanted and best == len(wanted):
            whole += 1
            used.add(best_at)
        elif best >= max(2, len(wanted) // 2):
            partial += 1
            used.add(best_at)
    return RecordJudgement(
        whole=whole, partial=partial, unmatched=len(held) - len(used), total=len(truth)
    )
