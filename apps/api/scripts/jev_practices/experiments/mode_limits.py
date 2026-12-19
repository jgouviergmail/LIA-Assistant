"""Engine choice on the SHAPES real turns were sent to the loop for (development, 2026-12).

The requests recorded with the reasons ``computed`` and ``open_ended`` were read with the
owner's agreement, and only their shapes are kept here, with fictional names: a number
that limits a lookup (« my 3 latest … », « the 2 nearest … »), all the details or a
summary of one named thing, a browsing errand. Beside them, their adverse pairs: the same
numbers in a request that really asks for a figure worked out from results.

``previous`` asks the questions shipped until 2026-12-15, kept here as constants now that
the prompt files carry the frozen wording. Each other variant completes two sides: a
number that only limits what is returned is no figure to work out; all the details or a
summary of what the request names is no open-ended work. The frozen variant must equal
what the files ship: the experiment refuses to run otherwise.

Two rounds. The first chose the open-ended side and a limit clause; the cold review of
the same day showed that clause reading a ranking to work out as a limit, so a second
round compares three wordings of the computed side — on calibration only, the rankings
that showed the defect included — before one is frozen and read on what was written after.
"""

from __future__ import annotations

from typing import Any

from scripts.jev_practices.trial import Trial

#: (language, request, the condition that really sends it to the loop or None).
SHAPES: tuple[tuple[str, str, str | None], ...] = (
    ("fr", "mes 3 derniers fichiers modifiés", None),
    ("fr", "les 2 randonnées proches de chez moi ?", None),
    ("fr", "affiche les deux dernières vidéos publiées de la chaîne Tech Matin", None),
    ("fr", "recherche les deux dernières vidéos publiées de la chaîne Tech Matin", None),
    (
        "fr",
        "affiche les informations des deux dernières vidéos publiées de la chaîne Tech Matin",
        None,
    ),
    ("en", "show me my five most recent emails", None),
    ("en", "the three nearest pharmacies", None),
    ("es", "mis 4 últimas tareas creadas", None),
    ("de", "die zwei nächsten Termine in meinem Kalender", None),
    ("it", "le ultime tre note che ho archiviato", None),
    ("zh", "我最近的三封邮件", None),
    ("fr", "donne-moi les 10 premiers résultats pour « vélo électrique »", None),
    ("en", "list the top 5 restaurants near the station", None),
    ("fr", "fais une synthèse de mon profil LinkedIn", None),
    ("en", "give me all the details of my next appointment", None),
    ("es", "muéstrame toda la información del contacto Marta Ruiz", None),
    ("fr", "recherche Marc Dubois", None),
    (
        "fr",
        "va sur le site de Nordmart et regarde si j'ai des avoirs disponibles sur mon compte",
        None,
    ),
    ("fr", "quelle est la durée totale de mes 3 prochaines réunions ?", "computed"),
    ("en", "what's the average length of my last 5 meetings?", "computed"),
    ("es", "¿cuánto suman mis 2 últimas facturas?", "computed"),
    ("de", "Wie viele Tage sind es noch bis zu meinem übernächsten Termin?", "computed"),
    ("it", "quale dei miei ultimi 3 ordini è costato di più?", "computed"),
    ("zh", "我最近五封邮件里,哪个发件人出现得最多?", "computed"),
    ("fr", "va sur le site de Nordmart et trouve la carte graphique la moins chère", "computed"),
    ("fr", "prépare-moi tout ce qu'il faut savoir avant mon rendez-vous de jeudi", "open_ended"),
    ("en", "look into my last 3 invoices and tell me what I should worry about", "open_ended"),
    # Added with the second and third wordings of the open-ended side: the adverse pairs of
    # « a summary of ONE named item » — a review of an open set stays open-ended work.
    ("fr", "fais-moi le point sur mes projets en cours", "open_ended"),
    ("en", "give me a rundown of my week", "open_ended"),
    ("es", "ponme al día de todo lo que tengo pendiente", "open_ended"),
    ("fr", "fais-moi une synthèse du dernier compte rendu de réunion", None),
    ("de", "fasse mir alle Infos zu meinem nächsten Termin zusammen", None),
    ("it", "riassumimi l'ultima mail della banca", None),
)

#: Both criteria as they shipped until 2026-12-15, (true side, false side): what every
#: variant is compared with.
PREVIOUS_COMPUTED = (
    "A total, a sum of durations or amounts, an average, a number of days between today and "
    "something still to be found, the busiest day, a ranking by count: the numbers to combine "
    "are only known once results are read.",
    "No figure is asked, or the figure is read as it stands in one result, or every number "
    "to combine is already written in the request.",
)
PREVIOUS_OPEN_ENDED = (
    "A briefing, a plan, an organisation, a review, an investigation, a research, "
    "« everything about X », « what should I prepare »: the assistant must decide what to "
    "look at and when it has enough.",
    "The request names what it wants: specific items, a count, a date, a fact, one action.",
)
_NO_FIGURE = PREVIOUS_COMPUTED[1].rstrip(".")
_RANKING_NAMED = (
    "A total, a sum of durations or amounts, an average, a number of days between today and "
    "something still to be found, the busiest day, a ranking by count or by amount (who "
    "writes most, the most expensive orders), however many places it asks for: the numbers "
    "to combine or compare are only known once results are read."
)
_RANKING_EXAMPLES = (
    "A total, a sum of durations or amounts, an average, a number of days between today and "
    "something still to be found, the busiest day, a ranking by count or by amount{places} "
    "(the three people who write most, the five most expensive orders): the numbers to "
    "combine are only known once results are read."
)
_HOW_MANY = (
    ", or a number in the request only limits how many items to return (the two latest, the "
    "three nearest, the first ten results)."
)
#: (true side, false side) of the computed condition, by variant. ``limit`` is the first
#: round's: quoting « the top five » and « which ones », it read a ranking that has to be
#: worked out as a limit (the cold review of the same day: a ranking by amount leaked, a
#: ranking by count fell from 0.96 to 0.25 against the 0.20 margin). The three others are
#: the second round's candidates.
COMPUTED: dict[str, tuple[str, str]] = {
    "limit": (
        PREVIOUS_COMPUTED[0],
        _NO_FIGURE + ", or a number in the request only limits how many items to return or "
        "which ones (the two latest, the three nearest, the top five).",
    ),
    "limit_only": (PREVIOUS_COMPUTED[0], _NO_FIGURE + _HOW_MANY),
    "limit_vs_rank": (_RANKING_NAMED, _NO_FIGURE + _HOW_MANY),
    "source_order": (
        _RANKING_NAMED,
        _NO_FIGURE + ", or a number in the request only limits how many items a lookup "
        "returns, in an order the source itself gives: by date, by distance or by its own "
        "ranking (the two latest, the three nearest, the first ten results).",
    ),
    # « or compare » made a comparison of two given places a figure to work out (« is it
    # warmer in Oslo or in Stockholm », 0.2 up to 0.7): the two next name the rankings only.
    "rank_named": (
        _RANKING_EXAMPLES.format(places=""),
        _NO_FIGURE + _HOW_MANY,
    ),
    "rank_any_number": (
        _RANKING_EXAMPLES.format(places=", however many places it asks for"),
        _NO_FIGURE + _HOW_MANY,
    ),
}
NAMES = "The request names what it wants: specific items, a count, a date, a fact, one action. "
KNOWN = (
    "asking what the assistant knows, remembers or has on record about one named person, "
    "place or thing"
)
#: (true side, false side) of the open-ended condition, by variant. The first lost margin on
#: two labelled cases (« fais-moi le point sur … », 0.94 down to 0.68): « a summary of
#: items » also described a review of an open set. The two others name ONE item.
OPEN_ENDED: dict[str, tuple[str, str]] = {
    "limits_v2": (
        "A briefing, a plan, an organisation, a review, an investigation, a research to carry "
        "out, « what should I prepare »: the assistant must decide what to look at and when "
        "it has enough.",
        NAMES + "All the details, or a summary, of items the request names or counts is a "
        "lookup, not an open-ended piece of work. A" + KNOWN[1:] + " is a single lookup too.",
    ),
    "one_item": (
        "A briefing, a plan, an organisation, a review of a period or of several matters, an "
        "investigation, a research to carry out, « what should I prepare »: the assistant "
        "must decide what to look at and when it has enough.",
        NAMES + "All the details of, or a summary of, ONE item it names (a message, an "
        "appointment, a contact, a profile, a page) is a lookup of that item; so is " + KNOWN + ".",
    ),
    "named_items": (
        "A briefing, a plan, an organisation, a review of a period or of several matters, an "
        "investigation, a research to carry out, « what should I prepare »: the assistant "
        "must decide what to look at and when it has enough.",
        NAMES + "All the details of, or a summary of, what it names — one message, "
        "appointment, contact, profile or page, or the messages of a named sender — is a "
        "lookup; so is " + KNOWN + ".",
    ),
}


#: Variant → (its computed wording, its open-ended wording). The first three are the first
#: round (the open-ended side chosen there: ``one_item``, the best margins on the labelled
#: open-ended cases, 0.86 at the lowest); the last three are the second round, on that side.
VARIANTS: dict[str, tuple[str, str]] = {
    "limits_v2": ("limit", "limits_v2"),
    "one_item": ("limit", "one_item"),
    "named_items": ("limit", "named_items"),
    "limit_only": ("limit_only", "one_item"),
    "limit_vs_rank": ("limit_vs_rank", "one_item"),
    "source_order": ("source_order", "one_item"),
    "rank_named": ("rank_named", "one_item"),
    "rank_any_number": ("rank_any_number", "one_item"),
}
#: A second-round candidate is read on calibration alone until it is the frozen one.
SECOND_ROUND = frozenset(
    {"limit_only", "limit_vs_rank", "source_order", "rank_named", "rank_any_number"}
)
#: The wording the prompt files ship: the experiment refuses to run when they differ.
#: Second round: no leak on calibration, the nearest labelled figure at 0.83 against the
#: 0.20 margin (0.14 with the first round's clause), 89 % of the plannable cases kept.
FROZEN = "rank_named"
#: Sixteen requests written AFTER that freeze and never used to choose a word: limits and
#: one-item lookups on one side, figures to work out and reviews of an open set on the other.
AFTER_THE_FREEZE: tuple[tuple[str, str, str | None], ...] = (
    ("fr", "les 4 derniers documents que j'ai ouverts", None),
    ("en", "my next two reminders", None),
    ("de", "zeig mir die drei neuesten Notizen", None),
    ("zh", "离我最近的两家药店", None),
    ("es", "dame todos los detalles de la factura de Iberdrola", None),
    ("it", "fammi un riassunto del profilo di Giulia Rossi", None),
    ("en", "summarise the page I saved yesterday", None),
    ("fr", "donne-moi toutes les infos sur ma prochaine réunion", None),
    ("fr", "combien ai-je dépensé au total sur mes 4 dernières commandes ?", "computed"),
    ("en", "which of my next three meetings is the longest?", "computed"),
    ("de", "wie lange dauern meine zwei nächsten Termine zusammen?", "computed"),
    ("zh", "我最近三张发票的平均金额是多少?", "computed"),
    ("es", "hazme un repaso de todo lo que pasó esta semana", "open_ended"),
    ("it", "fammi il punto sulle mie pratiche aperte", "open_ended"),
    ("en", "review my month and tell me what stands out", "open_ended"),
    ("fr", "prépare-moi un bilan de mes dossiers clients", "open_ended"),
)
#: Written at the cold review of the same day, after the freeze: the limit clause quotes
#: « the top five », and a ranking BY COUNT or by amount also carries a number — here the
#: number is how many places to rank, and the figures still have to be worked out. The two
#: last ask for a summary of ONE named MATTER, which is no single item: two careful readers
#: could label them either way (``None`` twice: reported, never counted).
RANKED: tuple[tuple[str, str, str | None, bool], ...] = (
    ("fr", "quels sont les 3 contacts qui m'écrivent le plus ?", "computed", False),
    ("en", "who are my top 5 senders this month?", "computed", False),
    ("de", "welche drei Tage waren letzten Monat am vollsten?", "computed", False),
    ("es", "¿cuáles son las 3 personas con las que más me reúno?", "computed", False),
    ("it", "quali sono i 2 giorni più carichi della prossima settimana?", "computed", False),
    ("zh", "这个月给我发邮件最多的三个人是谁?", "computed", False),
    ("fr", "mes 3 plus gros postes de dépenses ce mois-ci", "computed", False),
    ("en", "the top five most expensive orders this year", "computed", False),
    ("fr", "fais-moi une synthèse du projet Alpha", None, True),
    ("fr", "donne-moi tous les détails du dossier Martin", None, True),
)
#: Eighteen requests written AFTER the second freeze and never used to choose a word: a
#: number that limits a lookup or a comparison of two given things on one side, a ranking
#: by count or by amount on the other. « Best reviewed » ranks by a figure every result
#: carries, which one lookup returns: two careful readers could label it either way.
AFTER_THE_SECOND_FREEZE: tuple[tuple[str, str, str | None, bool], ...] = (
    ("fr", "montre-moi les 5 fichiers les plus récents de mon Drive", None, False),
    ("en", "the two closest bakeries to my office", None, False),
    ("de", "die ersten fünf Treffer für « Wanderschuhe »", None, False),
    ("es", "mis tres próximos recordatorios", None, False),
    ("zh", "我最新的两条笔记", None, False),
    ("en", "show me the top 3 results for « standing desk »", None, False),
    ("fr", "quels sont mes 2 prochains rendez-vous ?", None, False),
    ("fr", "fait-il plus froid à Lyon ou à Lille demain ?", None, False),
    ("en", "which is closer to my office, the gym or the pool?", None, False),
    ("it", "i 4 ristoranti meglio recensiti vicino al Duomo", None, True),
    ("fr", "quels sont les 5 expéditeurs qui m'ont le plus écrit cette année ?", "computed", False),
    ("en", "my three most expensive purchases last month", "computed", False),
    ("de", "an welchen zwei Tagen habe ich diese Woche die meisten Termine?", "computed", False),
    ("es", "¿en qué 3 categorías gasté más este trimestre?", "computed", False),
    ("it", "chi sono le 4 persone che incontro più spesso?", "computed", False),
    ("zh", "我上个月花费最高的三笔订单是哪些?", "computed", False),
    ("en", "rank my last 5 invoices by amount", "computed", False),
    (
        "fr",
        "combien de mails ai-je reçus de chacun de mes 3 principaux correspondants ?",
        "computed",
        False,
    ),
)


def _with_criteria(
    specs: dict[str, dict[str, Any]], computed: tuple[str, str], open_ended: tuple[str, str]
) -> dict[str, dict[str, Any]]:
    """The four questions, two of them under the given (true side, false side)."""

    def under(key: str, sides: tuple[str, str]) -> dict[str, Any]:
        return {**specs[key], "criteria": {"true": sides[0], "false": sides[1]}}

    return {
        **specs,
        "computed": under("computed", computed),
        "open_ended": under("open_ended", open_ended),
    }


def previous(specs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The four questions as they shipped until 2026-12-15."""
    return _with_criteria(specs, PREVIOUS_COMPUTED, PREVIOUS_OPEN_ENDED)


def reworded(specs: dict[str, dict[str, Any]], variant: str) -> dict[str, dict[str, Any]]:
    """The four questions under a variant's two wordings."""
    computed, open_ended = VARIANTS[variant]
    return _with_criteria(specs, COMPUTED[computed], OPEN_ENDED[open_ended])


def _read_everywhere(variant: str) -> bool:
    return variant not in SECOND_ROUND or variant == FROZEN


async def trials() -> list[Trial]:
    """The real shapes under every wording, then the corpora and the end-to-end requests."""
    from scripts.agents.execution_mode_corpus import CASES, PROPERTIES
    from scripts.agents.measure_engine_choice_turns import REQUESTS
    from scripts.jev_practices.experiments.execution_mode import FRESH, FRESH_AFTER_REWORDING
    from src.domains.agents.services.analysis.jev_execution_mode import shape_questions

    shipped = {key: question.model_dump() for key, question in shape_questions().items()}
    asked = {"previous": previous(shipped), **{name: reworded(shipped, name) for name in VARIANTS}}
    if asked[FROZEN] != shipped:
        raise RuntimeError("the shipped questions are no longer the wording frozen here")
    out: list[Trial] = []

    def add(
        case: str, split: str, variant: str, text: str, flags: dict[str, Any], needs: bool
    ) -> None:
        out.append(
            Trial(
                exp="mode_limits",
                case=case,
                split=split,
                variant=variant,
                state={"request": text},
                specs=asked[variant],
                gold={**flags, "needs_loop": needs, "ambiguous": bool(flags.get("ambiguous"))},
                meta={"text": text},
            )
        )

    for index, (_lang, text, condition) in enumerate(SHAPES):
        flags = {name: name == condition for name in PROPERTIES}
        for variant in asked:
            add(f"shape{index:02d}", "shapes", variant, text, flags, condition is not None)
    for variant in VARIANTS:
        for case in CASES:
            if case.split != "calibration" and not _read_everywhere(variant):
                continue
            flags = {name: bool(getattr(case, name)) for name in PROPERTIES}
            flags["ambiguous"] = case.ambiguous
            add(case.case_id, case.split, variant, case.text, flags, case.needs_loop)
        if not _read_everywhere(variant):
            continue
        for name, cases in (("fresh", FRESH), ("fresh2", FRESH_AFTER_REWORDING)):
            for index, (_lang, text, condition) in enumerate(cases):
                flags = {key: key == condition for key in PROPERTIES}
                add(f"{name}{index:02d}", name, variant, text, flags, condition is not None)
    for index, (_lang, text, condition) in enumerate(AFTER_THE_FREEZE):
        flags = {key: key == condition for key in PROPERTIES}
        for variant in ("previous", FROZEN):
            add(f"frozen{index:02d}", "fresh3", variant, text, flags, condition is not None)
    # The rankings showed the first round's defect: they are the second round's calibration.
    for index, (_lang, text, condition, ambiguous) in enumerate(RANKED):
        flags = {**{key: key == condition for key in PROPERTIES}, "ambiguous": ambiguous}
        for variant in ("previous", "one_item", *sorted(SECOND_ROUND)):
            add(f"ranked{index:02d}", "fresh4", variant, text, flags, condition is not None)
    for index, (_lang, text, condition, ambiguous) in enumerate(AFTER_THE_SECOND_FREEZE):
        flags = {**{key: key == condition for key in PROPERTIES}, "ambiguous": ambiguous}
        for variant in ("previous", FROZEN):
            add(f"second{index:02d}", "fresh5", variant, text, flags, condition is not None)
    # The requests the end-to-end bench plays in both engines: one plan answers each.
    absent = dict.fromkeys(PROPERTIES, False)
    for index, request in enumerate(REQUESTS):
        for variant in ("previous", FROZEN):
            add(f"e2e{index:02d}", "e2e", variant, request.prompt, absent, False)
    return out
