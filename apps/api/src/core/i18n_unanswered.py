"""What the person reads when the answering model gave no answer (6 languages).

Data module (SLOC-cap exempt family, core/i18n_*). Backend-canonical language
codes: ``zh-CN`` for Chinese; every raw variant routes through the single
``normalize_language`` chokepoint — never ad-hoc ``language[:2]`` slicing.

Two cases, said as they are (ADR-303 amendment 2026-11-24): the model's
provider declined to write the answer, or the model returned nothing. Neither
sentence claims anything about what the turn did: its acts are told by their
own channels, and a sentence here cannot know them.
"""

from __future__ import annotations

from typing import Final, Literal

from src.core.i18n import resolve_language

#: Why no answer came: the provider declined, or the model returned nothing.
UnansweredKind = Literal["refused", "empty"]

UNANSWERED_MESSAGES: Final[dict[str, dict[str, str]]] = {
    "en": {
        "refused": (
            "I couldn't write this answer: the model in charge of writing it declined. "
            "You can try again; if it happens again, your instance's administrator can "
            "choose another response model."
        ),
        "empty": (
            "I couldn't write this answer: the model in charge of writing it returned "
            "nothing. You can try again."
        ),
    },
    "fr": {
        "refused": (
            "Je n'ai pas pu rédiger cette réponse : le modèle chargé de l'écrire l'a refusée. "
            "Tu peux réessayer ; si cela se reproduit, l'administrateur de ton instance peut "
            "choisir un autre modèle de réponse."
        ),
        "empty": (
            "Je n'ai pas pu rédiger cette réponse : le modèle chargé de l'écrire n'a rien "
            "renvoyé. Tu peux réessayer."
        ),
    },
    "de": {
        "refused": (
            "Ich konnte diese Antwort nicht verfassen: Das Modell, das sie schreiben sollte, "
            "hat abgelehnt. Du kannst es erneut versuchen; passiert das wieder, kann die "
            "Administration deiner Instanz ein anderes Antwortmodell wählen."
        ),
        "empty": (
            "Ich konnte diese Antwort nicht verfassen: Das Modell, das sie schreiben sollte, "
            "hat nichts zurückgegeben. Du kannst es erneut versuchen."
        ),
    },
    "es": {
        "refused": (
            "No he podido redactar esta respuesta: el modelo encargado de escribirla la ha "
            "rechazado. Puedes volver a intentarlo; si vuelve a ocurrir, quien administra tu "
            "instancia puede elegir otro modelo de respuesta."
        ),
        "empty": (
            "No he podido redactar esta respuesta: el modelo encargado de escribirla no ha "
            "devuelto nada. Puedes volver a intentarlo."
        ),
    },
    "it": {
        "refused": (
            "Non è stato possibile scrivere questa risposta: il modello incaricato di scriverla "
            "l'ha rifiutata. Puoi riprovare; se succede di nuovo, chi amministra la tua istanza "
            "può scegliere un altro modello di risposta."
        ),
        "empty": (
            "Non è stato possibile scrivere questa risposta: il modello incaricato di scriverla "
            "non ha restituito nulla. Puoi riprovare."
        ),
    },
    "zh-CN": {
        "refused": (
            "无法撰写这条回复：负责撰写的模型拒绝了。你可以重试；如果再次发生，"
            "你所在实例的管理员可以选择其他回复模型。"
        ),
        "empty": "无法撰写这条回复：负责撰写的模型没有返回任何内容。你可以重试。",
    },
}


def unanswered_message(kind: UnansweredKind, language: str | None) -> str:
    """The sentence the person reads in place of an answer that was not written.

    Args:
        kind: ``refused`` when the provider declined, ``empty`` when nothing came back.
        language: The person's language; the declared one when None (ADR-323).

    Returns:
        The sentence, in the person's language.
    """
    return UNANSWERED_MESSAGES[resolve_language(language)][kind]


__all__ = ["UNANSWERED_MESSAGES", "UnansweredKind", "unanswered_message"]
