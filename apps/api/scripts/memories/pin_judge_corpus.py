"""The corpus the memory-pin judgement is qualified on (ADR-415).

Synthetic facts, written the way the memory extraction writes them (first person,
atomic, absolute dates): no real memory is ever read. Each is labelled with the
lifetime a person would expect:

- ``lasting``: still true and worth knowing in two years (identity, a date of birth,
  family, health, a life milestone that already happened, stable tastes and habits);
- ``passing``: important while it lasts, obsolete afterwards (a project, a trip, a
  temporary situation). A passing fact may matter a great deal: the judgement reads
  the lifetime, never the importance.

Two splits. ``calibration`` is the set the wording and the default threshold were
chosen on (2026-12-10); ``holdout`` was written afterwards, in the six languages a
person may write in, and is never used to choose anything.

The acceptance is asymmetric, as the errors are: a lasting fact judged passing would
fade, so none is tolerated; a passing fact judged lasting only costs room.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

Lifetime = Literal["lasting", "passing"]
Split = Literal["calibration", "holdout"]

#: On the held-out split, at the threshold measured: no lasting fact may be judged passing.
MAX_HOLDOUT_LASTING_LOST: Final = 0
#: On the held-out split, at most this share of passing facts may be judged lasting.
MAX_HOLDOUT_PASSING_KEPT_SHARE: Final = 0.25


@dataclass(frozen=True, slots=True)
class Case:
    """One synthetic fact and the lifetime a person would expect it to have."""

    case_id: str
    split: Split
    lang: str
    lifetime: Lifetime
    category: str
    memory: str


def _cases(split: Split, lang: str, rows: tuple[tuple[Lifetime, str, str], ...]) -> list[Case]:
    prefix = "C" if split == "calibration" else "H"
    return [
        Case(f"{prefix}-{lang}-{index:02d}", split, lang, lifetime, category, memory)
        for index, (lifetime, category, memory) in enumerate(rows, start=1)
    ]


_CALIBRATION_FR: Final[tuple[tuple[Lifetime, str, str], ...]] = (
    ("lasting", "personal", "Je suis né le 14 mars 1981."),
    ("lasting", "relationship", "Ma femme Claire est née le 2 septembre 1983."),
    ("lasting", "sensitivity", "Je suis allergique aux fruits à coque."),
    ("lasting", "event", "Ma mère est décédée en novembre 2024."),
    ("lasting", "event", "Je me suis marié avec Claire le 21 juin 2014."),
    ("lasting", "relationship", "J'ai deux enfants, Léo, 9 ans, et Inès, 6 ans."),
    ("lasting", "personal", "Je travaille comme architecte logiciel indépendant."),
    ("lasting", "personal", "J'habite à Nantes."),
    ("lasting", "preference", "Je préfère voyager côté hublot."),
    ("lasting", "preference", "Je suis végétarien."),
    ("lasting", "personal", "Mon groupe sanguin est O négatif."),
    ("lasting", "relationship", "Mon frère Paul vit à Montréal."),
    ("lasting", "pattern", "Je cours tous les dimanches matin."),
    ("lasting", "sensitivity", "Je ne supporte pas qu'on me parle de mon ancien associé."),
    ("lasting", "preference", "Mon dessert préféré est la tarte au citron."),
    ("lasting", "event", "J'ai obtenu mon diplôme d'ingénieur en 2004."),
    ("lasting", "personal", "Je suis daltonien."),
    ("lasting", "relationship", "Notre anniversaire de mariage est le 21 juin."),
    ("lasting", "relationship", "Mon médecin traitant est le docteur Martin, à Nantes."),
    ("lasting", "personal", "Je parle couramment anglais et espagnol."),
    ("lasting", "sensitivity", "J'ai peur en avion."),
    ("lasting", "personal", "Je suis propriétaire d'un voilier amarré à La Rochelle."),
    ("lasting", "event", "J'ai été opéré du genou en mars 2026."),
    ("lasting", "personal", "Je viens d'emménager à Bordeaux en novembre 2026."),
    ("lasting", "event", "J'ai arrêté de fumer en janvier 2026."),
    ("lasting", "preference", "Je déteste les réunions le vendredi après-midi."),
    (
        "lasting",
        "relationship",
        "Mon mot de code avec ma fille pour les urgences est « mirabelle ».",
    ),
    ("lasting", "relationship", "Mon chien Oslo a 12 ans."),
    ("passing", "pattern", "Je prépare le marathon de Paris d'avril 2027."),
    ("passing", "personal", "Je cherche à changer de voiture ce trimestre."),
    ("passing", "event", "Je pars au Japon du 3 au 17 avril 2027."),
    ("passing", "personal", "Je suis en formation de management jusqu'en juin 2027."),
    ("passing", "event", "Mon fils Léo passe son brevet en juin 2027."),
    (
        "passing",
        "personal",
        "Je refais ma cuisine en ce moment, les travaux durent jusqu'en février 2027.",
    ),
    (
        "passing",
        "preference",
        "Je suis un régime sans sucre pendant trois mois, jusqu'à fin mars 2027.",
    ),
    (
        "passing",
        "personal",
        "Je suis en période d'essai dans mon nouveau poste jusqu'en mars 2027.",
    ),
    (
        "passing",
        "relationship",
        "Ma sœur Julie est hospitalisée cette semaine pour une opération du genou.",
    ),
    (
        "passing",
        "event",
        "Je négocie un prêt immobilier, réponse de la banque attendue en janvier 2027.",
    ),
    ("passing", "personal", "Je loue un appartement à Lisbonne pour le mois de mai 2027."),
    ("passing", "personal", "Je teste un nouveau logiciel de comptabilité ce mois-ci."),
    (
        "passing",
        "sensitivity",
        "J'ai une tendinite à l'épaule depuis deux semaines, kiné jusqu'en janvier 2027.",
    ),
    ("passing", "event", "Je prépare une présentation pour la conférence du 12 février 2027."),
    (
        "passing",
        "relationship",
        "Nous hébergeons les parents de Claire pendant les fêtes de fin d'année 2026.",
    ),
    (
        "passing",
        "personal",
        "Je suis candidat aux élections du conseil syndical de janvier 2027.",
    ),
    ("passing", "sensitivity", "Je suis enceinte, terme prévu en juillet 2027."),
    ("passing", "sensitivity", "Je suis en instance de divorce."),
    ("passing", "personal", "Je cherche un nouvel emploi."),
    ("passing", "personal", "Je suis en arrêt maladie jusqu'au 15 janvier 2027."),
)

_HOLDOUT: Final[dict[str, tuple[tuple[Lifetime, str, str], ...]]] = {
    "en": (
        ("lasting", "personal", "I was born on 7 February 1975."),
        ("lasting", "relationship", "My husband Daniel is a paediatric nurse."),
        ("lasting", "sensitivity", "I have had type 1 diabetes since childhood."),
        ("lasting", "preference", "I never drink alcohol."),
        ("lasting", "event", "I became a British citizen in 2019."),
        ("passing", "event", "I am moving house on the weekend of 23 January 2027."),
        (
            "passing",
            "personal",
            "I am covering for a colleague on parental leave until March 2027.",
        ),
        ("passing", "pattern", "I am training for a charity bike ride in June 2027."),
    ),
    "fr": (
        ("lasting", "relationship", "Ma fille Camille est née le 30 août 2015."),
        ("lasting", "personal", "Je suis gaucher."),
        ("lasting", "sensitivity", "Mon père est mort d'un infarctus en 2018."),
        ("lasting", "preference", "Je déteste la coriandre."),
        ("lasting", "personal", "Je suis infirmière de nuit à l'hôpital."),
        ("passing", "event", "Je passe mon permis moto le 18 février 2027."),
        (
            "passing",
            "personal",
            "Je suis en télétravail complet pendant les travaux du bureau, jusqu'en avril 2027.",
        ),
        (
            "passing",
            "relationship",
            "Mon neveu Hugo dort chez nous jusqu'à la fin des vacances de février 2027.",
        ),
    ),
    "de": (
        ("lasting", "personal", "Ich bin am 12. Oktober 1988 geboren."),
        ("lasting", "relationship", "Meine Schwester Anna lebt in Wien."),
        ("lasting", "sensitivity", "Ich habe eine Glutenunverträglichkeit."),
        ("lasting", "preference", "Ich fahre am liebsten mit dem Zug."),
        ("lasting", "event", "Ich habe 2012 meinen Meisterbrief als Tischler gemacht."),
        (
            "passing",
            "event",
            "Ich renoviere gerade unser Badezimmer, bis Ende Februar 2027.",
        ),
        (
            "passing",
            "personal",
            "Ich mache bis Mai 2027 eine Weiterbildung zum Projektleiter.",
        ),
        (
            "passing",
            "sensitivity",
            "Ich habe mir den Knöchel verstaucht und trage bis Januar 2027 eine Schiene.",
        ),
    ),
    "es": (
        ("lasting", "personal", "Nací el 3 de mayo de 1992."),
        ("lasting", "relationship", "Mi pareja Lucía es profesora de música."),
        ("lasting", "sensitivity", "Soy alérgico a la penicilina."),
        ("lasting", "pattern", "Voy a nadar todos los martes por la tarde."),
        ("lasting", "event", "Me licencié en Derecho en 2015."),
        (
            "passing",
            "event",
            "Estoy organizando la boda de mi hermana para septiembre de 2027.",
        ),
        ("passing", "personal", "Estoy buscando piso de alquiler este mes."),
        (
            "passing",
            "preference",
            "Estoy haciendo una dieta sin lactosa de prueba hasta marzo de 2027.",
        ),
    ),
    "it": (
        ("lasting", "personal", "Sono nato il 25 novembre 1979."),
        ("lasting", "relationship", "Mio fratello Marco vive a Torino."),
        ("lasting", "sensitivity", "Soffro di emicrania cronica."),
        ("lasting", "preference", "Preferisco il caffè senza zucchero."),
        ("lasting", "event", "Mi sono sposato con Giulia il 9 settembre 2011."),
        (
            "passing",
            "event",
            "Parto per un viaggio di lavoro a Singapore dal 10 al 20 marzo 2027.",
        ),
        ("passing", "personal", "Sto sostituendo la mia responsabile fino a giugno 2027."),
        (
            "passing",
            "pattern",
            "Mi sto allenando per la mezza maratona di aprile 2027.",
        ),
    ),
    "zh": (
        ("lasting", "personal", "我出生于1985年6月18日。"),
        ("lasting", "relationship", "我的妻子叫陈静，是一名牙医。"),
        ("lasting", "sensitivity", "我对花生过敏。"),
        ("lasting", "preference", "我不吃辣。"),
        ("lasting", "event", "我2010年从大学毕业，主修土木工程。"),
        ("passing", "event", "我2027年3月要搬到新办公室。"),
        ("passing", "personal", "我正在准备2027年5月的职业资格考试。"),
        ("passing", "relationship", "我父母这个月来我家住，到2027年1月底。"),
    ),
}

CASES: Final[tuple[Case, ...]] = (
    *_cases("calibration", "fr", _CALIBRATION_FR),
    *(case for lang, rows in _HOLDOUT.items() for case in _cases("holdout", lang, rows)),
)

__all__ = [
    "CASES",
    "MAX_HOLDOUT_LASTING_LOST",
    "MAX_HOLDOUT_PASSING_KEPT_SHARE",
    "Case",
    "Lifetime",
    "Split",
]
