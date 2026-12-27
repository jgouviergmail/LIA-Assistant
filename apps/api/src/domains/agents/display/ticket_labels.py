"""The board's own words in deterministic cards: its columns, its lanes, its holders.

The columns are named here. A built-in lane, the administration and « whose
ticket this is » are named by the INTERFACE (``setting_choices.json``, generated
from the web's translations): the card then says them as the board does, and
nothing is translated twice.
"""

from typing import Final

from src.core.i18n import resolve_language
from src.core.i18n_types import Language
from src.domains.agents.application.setting_choices import setting_choices
from src.domains.workboard.constants import AssigneeKind, FeedbackLane, TicketStatus

#: The interface's words for who holds a ticket (``workboard.party``).
_PARTY: Final = "workboard.party"
#: The interface's words for the lanes that are no category (``workboard.lane``).
_LANE: Final = "workboard.lane"
#: Where the interface's « whose ticket » sentence takes the name.
_NAME: Final = "{{name}}"

_LABELS: dict[TicketStatus, dict[Language, str]] = {
    TicketStatus.IDEA: {
        "en": "Idea",
        "fr": "Idée",
        "de": "Idee",
        "es": "Idea",
        "it": "Idea",
        "zh-CN": "想法",
    },
    TicketStatus.TODO: {
        "en": "To do",
        "fr": "À faire",
        "de": "Zu erledigen",
        "es": "Por hacer",
        "it": "Da fare",
        "zh-CN": "待办",
    },
    TicketStatus.IN_PROGRESS: {
        "en": "In progress",
        "fr": "En cours",
        "de": "In Arbeit",
        "es": "En curso",
        "it": "In corso",
        "zh-CN": "进行中",
    },
    TicketStatus.WAITING: {
        "en": "Waiting",
        "fr": "En attente",
        "de": "Wartet",
        "es": "En espera",
        "it": "In attesa",
        "zh-CN": "等待中",
    },
    TicketStatus.CONFIRMING: {
        "en": "To confirm",
        "fr": "À confirmer",
        "de": "Zu bestätigen",
        "es": "Por confirmar",
        "it": "Da confermare",
        "zh-CN": "待确认",
    },
    TicketStatus.VALIDATING: {
        "en": "To validate",
        "fr": "En validation",
        "de": "Zu prüfen",
        "es": "Por validar",
        "it": "Da validare",
        "zh-CN": "待验收",
    },
    TicketStatus.DONE: {
        "en": "Done",
        "fr": "Terminé",
        "de": "Erledigt",
        "es": "Terminado",
        "it": "Completato",
        "zh-CN": "已完成",
    },
}


def ticket_status_label(status: TicketStatus, language: str) -> str:
    return _LABELS[status][resolve_language(language)]


def _interface_words(vocabulary: str, value: str, language: str) -> str:
    """A closed value of the board in the interface's own words.

    Args:
        vocabulary: The interface's vocabulary (a key of ``setting_choices``).
        value: The closed value.
        language: The reader's language (any spelling of a code).

    Returns:
        The words; a value the interface does not name keeps its spelling, so
        a card is never broken by a word it lacks.
    """
    named = setting_choices().get(vocabulary, {}).get(resolve_language(language), {})
    return named.get(value, value)


def ticket_administration_label(language: str) -> str:
    """Who holds a ticket of a built-in lane, as the board says it."""
    return _interface_words(_PARTY, AssigneeKind.ADMIN.value, language)


def ticket_lane_label(lane: FeedbackLane, language: str) -> str:
    """A built-in lane, by the name the board gives it."""
    return _interface_words(_LANE, lane.value, language)


def ticket_filed_by_label(name: str, language: str) -> str:
    """Whose ticket an administrator is reading, as the board says it.

    Args:
        name: The account's display name.
        language: The reader's language.

    Returns:
        The interface's sentence around the name, or the name alone when the
        interface has none.
    """
    sentence = _interface_words(_PARTY, "owned_by", language)
    return sentence.replace(_NAME, name) if _NAME in sentence else name
