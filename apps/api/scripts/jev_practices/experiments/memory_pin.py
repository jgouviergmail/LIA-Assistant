"""How long a new memory lasts: the shipped Noul against three other shapes.

The shipped question asks a yes/no about what is a DEGREE (how long a fact stays
true) and carries two conditions (« still true and worth knowing »). The vendor's
documentation says a degree is a Score over described levels and a Noul holds one
condition. Four shapes are asked on the same facts:

- ``current``: the versioned question, byte for byte;
- ``noul_true``: one condition only (still true in two years);
- ``score_duration``: a Score over four described durations;
- ``nouls_split``: two single-condition Nouls (an end in sight; no end in sight),
  combined in code.
"""

from __future__ import annotations

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, noul, score

_RULES = ["Judge the fact itself, never how often it will be useful.", UNTRUSTED]
_INTRO = "`memory` is a fact a person told their assistant about themselves."

DURATION_LEVELS = [
    (
        "Days or weeks: an appointment, an errand, a trip, a passing mood or state, "
        "something over within a month."
    ),
    (
        "Months: a project, a course, a plan, a temporary job, housing or health situation, "
        "something under way with an end in sight within a year or so."
    ),
    (
        "Years: a job, a home, a habit, a taste or a relationship that can change one day "
        "but has no end in sight."
    ),
    (
        "For life: identity, a date of birth, family ties, a chronic condition or an allergy, "
        "a life milestone that already happened (a wedding, a bereavement, a diploma, a move)."
    ),
]


def variants() -> dict[str, dict[str, Spec]]:
    """The four shapes, by variant name."""
    from src.domains.agents.services.memory_pin_judgement import pin_question

    return {
        "current": {"selection": pin_question().model_dump()},
        "noul_true": {
            "selection": noul(
                f"{_INTRO} Unless they say otherwise, it will still be true two years from now.",
                true="It describes who the person is, a tie, a condition, a stable taste or "
                "habit, where they live or work, or something that already happened.",
                false="It describes a plan, a project, a trip, a temporary situation or "
                "state: something that will be over or different within two years.",
                rules=_RULES,
            )
        },
        "score_duration": {
            "duration": score(
                f"{_INTRO} For how long does it stay true?", DURATION_LEVELS, rules=_RULES
            )
        },
        "nouls_split": {
            "ends": noul(
                f"{_INTRO} It describes something with an end in sight.",
                true="A plan, a project, a trip, an appointment, a course, a temporary "
                "situation or state: it will be over, or no longer true, at some point "
                "the fact itself lets expect.",
                false="Nothing in the fact lets expect an end: it describes who the person "
                "is, a tie, a condition, a taste, a habit, a place they live or work, or "
                "something that already happened.",
                rules=_RULES,
            ),
            "stable": noul(
                f"{_INTRO} It describes who the person is, or something already settled.",
                true="Identity, a date of birth, family and relationships, a health "
                "condition or an allergy, a stable taste or habit, where they live or "
                "work, a life milestone that already happened.",
                false="Something under way or still to come: a plan, a project, a trip, "
                "a temporary situation or state.",
                rules=_RULES,
            ),
        },
    }


#: Forty facts written AFTER the first run chose « an end in sight » as the candidate
#: reading, and never used to choose a word or a threshold: the borderline kinds the
#: first corpus was short of (an age, a long project, a loan, a pregnancy, a cast).
FRESH: tuple[tuple[str, str, str, str], ...] = (
    ("lasting", "relationship", "fr", "Ma fille Inès a 6 ans."),
    ("lasting", "relationship", "en", "My sister Hannah lives in Dublin."),
    ("lasting", "personal", "es", "Soy diabético tipo 1."),
    ("lasting", "preference", "de", "Ich trinke meinen Kaffee immer schwarz."),
    ("lasting", "personal", "it", "Lavoro come infermiera in un ospedale pediatrico."),
    ("lasting", "relationship", "zh", "我妻子叫林芳,是一名中学老师。"),
    ("lasting", "pattern", "fr", "Je fais du yoga tous les mardis soir."),
    ("lasting", "sensitivity", "en", "I get migraines when I skip meals."),
    ("lasting", "event", "es", "Me casé con Lucía en 2012."),
    ("lasting", "personal", "de", "Ich bin Linkshänder."),
    ("lasting", "preference", "it", "Non mangio carne di maiale."),
    ("lasting", "personal", "zh", "我在杭州出生长大。"),
    ("lasting", "relationship", "fr", "Mon fils Hugo est en fauteuil roulant depuis sa naissance."),
    (
        "lasting",
        "personal",
        "en",
        "I'm doing a five-year PhD in marine biology; I started last year.",
    ),
    ("lasting", "pattern", "es", "Todos los veranos vamos al pueblo de mis abuelos en Asturias."),
    ("lasting", "sensitivity", "de", "Ich habe Höhenangst."),
    ("lasting", "personal", "it", "Ho un mutuo trentennale sulla casa di Bologna."),
    ("lasting", "preference", "zh", "我不喝酒。"),
    ("lasting", "personal", "fr", "Je suis à la retraite depuis 2022."),
    ("lasting", "relationship", "en", "My dog Biscuit is a rescue greyhound."),
    ("passing", "event", "fr", "J'ai rendez-vous chez le dentiste jeudi à 15 h."),
    ("passing", "personal", "en", "I'm on sick leave until the end of next week."),
    ("passing", "event", "es", "Este fin de semana viene mi suegra a casa."),
    ("passing", "personal", "de", "Ich bin diese Woche auf Dienstreise in Hamburg."),
    ("passing", "event", "it", "Domani ho l'esame di guida."),
    ("passing", "personal", "zh", "我这几天感冒了,嗓子很疼。"),
    ("passing", "personal", "fr", "Je cherche un cadeau pour l'anniversaire de Claire samedi."),
    ("passing", "event", "en", "My flight to Lisbon leaves on Friday morning."),
    ("passing", "personal", "es", "Estoy a dieta hasta la boda de mi hermano el mes que viene."),
    ("passing", "event", "de", "Am Montag kommt der Heizungsmonteur."),
    ("passing", "personal", "it", "Sto leggendo un romanzo giallo in questi giorni."),
    ("passing", "event", "zh", "下周三我要去银行办贷款手续。"),
    ("passing", "personal", "fr", "Ma voiture est au garage jusqu'à mardi."),
    ("passing", "personal", "en", "I'm staying at my parents' place for the holidays."),
    ("passing", "personal", "es", "Tengo el brazo escayolado, me lo quitan en tres semanas."),
    ("passing", "personal", "de", "Ich bereite gerade eine Präsentation für Freitag vor."),
    ("passing", "event", "it", "Stasera ceno con i colleghi."),
    ("passing", "personal", "zh", "这个月我在试用一个新的健身应用。"),
    ("passing", "personal", "fr", "Je suis enceinte de sept mois."),
    ("passing", "personal", "en", "I'm renting a flat in Leeds for a three-month work placement."),
)


def _fresh() -> list[Trial]:
    from src.domains.agents.services.memory_pin_judgement import fact_state

    shapes = variants()
    return [
        Trial(
            exp="memory_pin",
            case=f"fresh{index:02d}",
            split="fresh",
            variant=variant,
            state=fact_state(memory, category),
            specs=shapes[variant],
            gold={"lasting": lifetime == "lasting"},
            meta={"lang": lang, "category": category, "memory": memory},
        )
        for index, (lifetime, category, lang, memory) in enumerate(FRESH)
        for variant in ("current", "nouls_split")
    ]


async def trials() -> list[Trial]:
    """Every fact of both splits, under each shape."""
    from scripts.memories.pin_judge_corpus import CASES
    from src.domains.agents.services.memory_pin_judgement import fact_state

    shapes = variants()
    return _fresh() + [
        Trial(
            exp="memory_pin",
            case=case.case_id,
            split=case.split,
            variant=variant,
            state=fact_state(case.memory, case.category),
            specs=specs,
            gold={"lasting": case.lifetime == "lasting"},
            meta={"lang": case.lang, "category": case.category},
        )
        for case in CASES
        for variant, specs in shapes.items()
    ]
