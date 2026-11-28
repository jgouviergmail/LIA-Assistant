"""Deterministic words for a ticket's contract and its order, in the board's vocabulary.

The chat's ticket card says what the screen's detail says (lot 29): the points a
ticket must reach, what the last check found, and the tickets it waits for. The
wording follows the board's own (``apps/web/locales/*/translation.json``,
``workboard.contract`` and ``workboard.order``), without the counts the screen
interpolates: a card states a figure beside its label, never inside a sentence
six plural rules would have to agree on.

A check that could not judge speaks in three voices, as on the board: the
account's limit was reached, the owner rewrote the points meanwhile, or the
check did not complete — whatever the technical cause, which the person can do
nothing about.
"""

from typing import Literal

from src.core.i18n import resolve_language
from src.core.i18n_types import Language
from src.domains.workboard.contract import ContractOutcome, CriterionStatus, UnverifiedReason

TermsLabel = Literal[
    "done_when", "closes_when_met", "comes_after", "followed_by", "hidden", "more", "waits_on"
]

_TERMS: dict[TermsLabel, dict[Language, str]] = {
    "done_when": {
        "en": "Done when",
        "fr": "Terminé quand",
        "de": "Erledigt, wenn",
        "es": "Terminado cuando",
        "it": "Completato quando",
        "zh-CN": "完成条件",
    },
    "closes_when_met": {
        "en": "Closes by itself once every point is met",
        "fr": "Se clôt de lui-même quand tous les points sont tenus",
        "de": "Schließt sich von selbst, sobald alle Punkte erfüllt sind",
        "es": "Se cierra solo cuando se cumplen todos los puntos",
        "it": "Si chiude da solo quando tutti i punti sono soddisfatti",
        "zh-CN": "所有要点达成后自动关闭",
    },
    "comes_after": {
        "en": "Comes after",
        "fr": "Vient après",
        "de": "Kommt nach",
        "es": "Va después de",
        "it": "Viene dopo",
        "zh-CN": "排在以下工单之后",
    },
    "followed_by": {
        "en": "Then",
        "fr": "Puis",
        "de": "Danach",
        "es": "Después",
        "it": "Poi",
        "zh-CN": "之后",
    },
    "hidden": {
        "en": "Other tickets you cannot see",
        "fr": "Autres tickets que tu ne vois pas",
        "de": "Weitere Tickets, die du nicht siehst",
        "es": "Otros tickets que no ves",
        "it": "Altri ticket che non vedi",
        "zh-CN": "你看不到的其他工单",
    },
    "more": {
        "en": "Other tickets not listed here",
        "fr": "Autres tickets non listés ici",
        "de": "Weitere Tickets, hier nicht aufgeführt",
        "es": "Otros tickets no listados aquí",
        "it": "Altri ticket non elencati qui",
        "zh-CN": "此处未列出的其他工单",
    },
    "waits_on": {
        "en": "Open tickets to finish first",
        "fr": "Tickets ouverts à terminer avant",
        "de": "Offene Tickets, die zuerst erledigt werden",
        "es": "Tickets abiertos que terminar antes",
        "it": "Ticket aperti da concludere prima",
        "zh-CN": "需先完成的未关闭工单",
    },
}

_STATUSES: dict[CriterionStatus, dict[Language, str]] = {
    CriterionStatus.MET: {
        "en": "Met",
        "fr": "Tenu",
        "de": "Erfüllt",
        "es": "Cumplido",
        "it": "Soddisfatto",
        "zh-CN": "已达成",
    },
    CriterionStatus.MISSING: {
        "en": "Missing",
        "fr": "Manquant",
        "de": "Fehlt",
        "es": "Falta",
        "it": "Mancante",
        "zh-CN": "未达成",
    },
    CriterionStatus.BLOCKED: {
        "en": "Needs you",
        "fr": "Besoin de toi",
        "de": "Braucht dich",
        "es": "Te necesita",
        "it": "Serve il tuo aiuto",
        "zh-CN": "需要你",
    },
}

_OUTCOMES: dict[ContractOutcome, dict[Language, str]] = {
    ContractOutcome.MET: {
        "en": "Every point is met.",
        "fr": "Tous les points sont tenus.",
        "de": "Alle Punkte sind erfüllt.",
        "es": "Se cumplen todos los puntos.",
        "it": "Tutti i punti sono soddisfatti.",
        "zh-CN": "所有要点均已达成。",
    },
    ContractOutcome.RETRY: {
        "en": "Points are missing: LIA is going again.",
        "fr": "Des points manquent : LIA reprend.",
        "de": "Es fehlen Punkte: LIA macht weiter.",
        "es": "Faltan puntos: LIA vuelve a intentarlo.",
        "it": "Mancano dei punti: LIA riprende.",
        "zh-CN": "仍有要点未达成：LIA 继续处理。",
    },
    ContractOutcome.UNMET: {
        "en": "Points are missing. The rest is yours to decide.",
        "fr": "Des points manquent. À toi de décider pour le reste.",
        "de": "Es fehlen Punkte. Über den Rest entscheidest du.",
        "es": "Faltan puntos. El resto lo decides tú.",
        "it": "Mancano dei punti. Sul resto decidi tu.",
        "zh-CN": "仍有要点未达成。其余的由你决定。",
    },
    ContractOutcome.BLOCKED: {
        "en": "LIA needs you to finish.",
        "fr": "LIA a besoin de toi pour terminer.",
        "de": "LIA braucht dich, um fertig zu werden.",
        "es": "LIA te necesita para terminar.",
        "it": "LIA ha bisogno di te per finire.",
        "zh-CN": "LIA 需要你才能完成。",
    },
}

UnverifiedVoice = Literal["failed", "quota", "changed"]

_UNVERIFIED: dict[UnverifiedVoice, dict[Language, str]] = {
    "failed": {
        "en": (
            "The check did not complete this time: check the points yourself "
            "before you validate."
        ),
        "fr": (
            "La vérification n'a pas abouti cette fois : vérifie les points "
            "toi-même avant de valider."
        ),
        "de": (
            "Die Prüfung ist diesmal nicht gelungen: Prüfe die Punkte selbst, "
            "bevor du bestätigst."
        ),
        "es": (
            "Esta vez la comprobación no se completó: comprueba tú los puntos " "antes de validar."
        ),
        "it": (
            "Questa volta la verifica non è riuscita: controlla tu i punti " "prima di convalidare."
        ),
        "zh-CN": "这次核对没有完成：确认之前请你自己检查各项要点。",
    },
    "quota": {
        "en": (
            "Not checked: your usage limit was reached. Check the points "
            "yourself before you validate."
        ),
        "fr": (
            "Non vérifié : ton plafond d'utilisation était atteint. Vérifie les "
            "points toi-même avant de valider."
        ),
        "de": (
            "Nicht geprüft: Dein Nutzungslimit war erreicht. Prüfe die Punkte "
            "selbst, bevor du bestätigst."
        ),
        "es": (
            "Sin comprobar: habías alcanzado tu límite de uso. Comprueba tú los "
            "puntos antes de validar."
        ),
        "it": (
            "Non verificato: avevi raggiunto il limite di utilizzo. Controlla tu "
            "i punti prima di convalidare."
        ),
        "zh-CN": "未核对：已达到你的用量上限。确认之前请你自己检查各项要点。",
    },
    "changed": {
        "en": "The points changed while LIA was working: the new ones were not checked.",
        "fr": (
            "Les points ont changé pendant que LIA travaillait : les nouveaux "
            "n'ont pas été vérifiés."
        ),
        "de": (
            "Die Punkte wurden geändert, während LIA arbeitete: Die neuen " "wurden nicht geprüft."
        ),
        "es": "Los puntos cambiaron mientras LIA trabajaba: los nuevos no se comprobaron.",
        "it": (
            "I punti sono cambiati mentre LIA lavorava: quelli nuovi non sono " "stati verificati."
        ),
        "zh-CN": "LIA 工作期间要点被修改：新的要点尚未核对。",
    },
}

#: The two causes the person can act on; every other one is « did not complete ».
_VOICES: dict[UnverifiedReason, UnverifiedVoice] = {
    UnverifiedReason.QUOTA: "quota",
    UnverifiedReason.CHANGED: "changed",
}


def terms_label(key: TermsLabel, language: str) -> str:
    """The heading or the caption of one part of a ticket's terms.

    Args:
        key: Which part.
        language: The reader's language (any spelling of a code).

    Returns:
        The words, in that language.
    """
    return _TERMS[key][resolve_language(language)]


def criterion_status_label(status: CriterionStatus, language: str) -> str:
    """What the last check found for one point.

    Args:
        status: The point's status.
        language: The reader's language.

    Returns:
        The board's word for it.
    """
    return _STATUSES[status][resolve_language(language)]


def contract_outcome_label(
    outcome: ContractOutcome, reason: UnverifiedReason | None, language: str
) -> str:
    """What the last check decided for the whole contract.

    Args:
        outcome: The decision.
        reason: Why nothing could be judged, on ``unverified``.
        language: The reader's language.

    Returns:
        The sentence the board says for it.
    """
    spoken = resolve_language(language)
    if outcome is ContractOutcome.UNVERIFIED:
        voice = _VOICES.get(reason, "failed") if reason is not None else "failed"
        return _UNVERIFIED[voice][spoken]
    return _OUTCOMES[outcome][spoken]
