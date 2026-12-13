"""The cards of what connects to the account: devices, channels, connectors, Live (ADR-410).

A signed-in device is named as the security settings name it (its name, else its
browser and system, else « Appareil inconnu »); the other devices are counted,
never listed, so a fleet stays bounded; a connector by its product name;
a Live provider's settings and reflexes in their screen's words and units. What
no row shows is said: a device in use whose answer may be cut, work that carries
on in the background, a provider authorisation other services keep, settings
that wait for the next Live session.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.core.constants import LIVE_DURATION_UNLIMITED
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_any,
    said_when_empty,
    said_when_set,
    said_when_true,
)
from src.domains.connectors.models import ConnectorType, get_connector_display_name

__all__ = [
    "CONNECTION_VIEWS",
    "budget_words",
    "connector_words",
    "device_words",
    "devices_count_words",
    "minutes_words",
    "preference_words",
    "seconds_words",
]

_SESSION: Final = "session_to_revoke"
_OTHERS: Final = "other_sessions_to_revoke"
_CHANNEL: Final = "channel_binding"
_DISCONNECTED: Final = "connector_to_disconnect"
_PREFERENCES: Final = "connector_preferences.preferences"
_LIVE: Final = "live_connector_settings.settings"
_REFLEXES: Final = "live_reflexes.values"
#: What a preference nobody set, and a ceiling nobody set, stand for (``Fact.nothing``).
_PROVIDER_DEFAULT: Final = "provider_default"
_NO_CEILING: Final = "no_ceiling"

_BACKGROUND: Final = Consequence("card.note.background_runs_continue")
_NEXT_SESSIONS: Final = Consequence("card.note.next_live_sessions")


def _record(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("A device that is not a record")
    return value


def device_words(value: object, context: CardContext) -> str:
    """A signed-in device as the security settings name it."""
    session = _record(value)
    name = session.get("device_name")
    if isinstance(name, str) and name:
        return name
    families = [
        part
        for part in (session.get("ua_family"), session.get("os_family"))
        if isinstance(part, str) and part
    ]
    return " · ".join(families) if families else context.labels["card.word.unknown_device"]


def devices_count_words(value: object, context: CardContext) -> str:
    """How many other devices are signed out — counted, never listed: a fleet stays
    bounded and the devices' own labels stay out of the conversation; none: nothing.
    """
    if not isinstance(value, list):
        raise ValueError("Devices that are not a list")
    return str(len(value)) if value else ""


def connector_words(value: object, context: CardContext) -> str:
    """A connector by its product's own name, the same in every language."""
    if not isinstance(value, str):
        raise ValueError("A connector type that is not a text")
    return get_connector_display_name(ConnectorType(value))


def preference_words(value: object, context: CardContext) -> str:
    """A connector preference; none set: the provider's own default."""
    if value == _PROVIDER_DEFAULT:
        return context.labels["card.word.provider_default"]
    if not isinstance(value, str):
        raise ValueError("A preference that is not a text")
    return value


def _duration(value: object, context: CardContext, word: str, unit: str) -> str:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("A duration that is not a whole number")
    if value == LIVE_DURATION_UNLIMITED:
        return context.labels["card.word.no_limit"]
    return context.labels[word].format(**{unit: value})


def seconds_words(value: object, context: CardContext) -> str:
    """A Live duration in seconds; the unlimited one says so."""
    return _duration(value, context, "card.word.seconds_count", "seconds")


def minutes_words(value: object, context: CardContext) -> str:
    """A Live duration in minutes; the unlimited one says so."""
    return _duration(value, context, "card.word.minutes_count", "minutes")


def budget_words(value: object, context: CardContext) -> str:
    """A spending ceiling per session, in euros; none set: no ceiling."""
    if value == _NO_CEILING:
        return context.labels["card.word.no_ceiling"]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("A ceiling that is not an amount")
    return context.labels["card.word.euros"].format(amount=f"{value:g}")


def _channel(show: Show) -> tuple[Fact, ...]:
    return (
        Fact(f"{_CHANNEL}.channel_type", "card.label.channel", Kind.CHOICE, choices="channel_type"),
        Fact(f"{_CHANNEL}.channel_username", "card.label.linked_as", show=show),
    )


def _connector(root: str) -> tuple[Fact, ...]:
    return (
        Fact(f"{root}.connector_type", "card.label.connector", Kind.OWN, words=connector_words),
        Fact(f"{root}.account_email", "card.label.account"),
    )


CONNECTION_VIEWS: Final[Mapping[str, View]] = {
    "device_session.revoke": View(
        nature=Nature.DELETE,
        family="session",
        facts=(
            Fact(_SESSION, "card.label.device", Kind.OWN, words=device_words),
            Fact(f"{_SESSION}.created_at", "card.label.signed_in_on", Kind.MOMENT),
            Fact(f"{_SESSION}.last_seen_at", "card.label.last_active", Kind.MOMENT),
            Fact(f"{_SESSION}.ip_trunc", "card.label.ip_address"),
        ),
        consequences=(
            Consequence("card.note.this_device_signed_out", f"{_SESSION}.current", said_when_true),
            _BACKGROUND,
        ),
    ),
    "device_sessions.revoke_others": View(
        nature=Nature.DELETE,
        family="session",
        facts=(
            Fact(
                f"{_OTHERS}.sessions",
                "card.label.devices_to_sign_out",
                Kind.OWN,
                words=devices_count_words,
            ),
        ),
        consequences=(
            Consequence("card.note.this_device_stays"),
            Consequence("card.note.no_other_device", f"{_OTHERS}.sessions", said_when_empty),
            Consequence(_BACKGROUND.label, f"{_OTHERS}.sessions", said_when_any),
        ),
    ),
    "channel_binding.unlink": View(
        nature=Nature.DELETE,
        family="channel",
        facts=_channel(Show.ALWAYS),
        consequences=(Consequence("card.note.channel_unlinked"),),
    ),
    "channel_binding.update": View(
        nature=Nature.UPDATE,
        family="channel",
        facts=(
            *_channel(Show.ALWAYS),
            Fact(
                f"{_CHANNEL}.is_active", "card.label.status", Kind.CHOICE, choices="channel.state"
            ),
        ),
    ),
    "connector_connection.unlink": View(
        nature=Nature.DELETE,
        family="connector",
        facts=(
            *_connector(_DISCONNECTED),
            Fact(f"{_DISCONNECTED}.created_at", "card.label.connected_on", Kind.MOMENT),
        ),
        consequences=(
            Consequence(
                "card.note.provider_grant_kept", f"{_DISCONNECTED}.oauth_grant_id", said_when_set
            ),
        ),
    ),
    "connector_preferences.update": View(
        nature=Nature.UPDATE,
        family="connector",
        facts=(
            *_connector("connector_preferences"),
            Fact(
                f"{_PREFERENCES}.default_calendar_name",
                "card.label.default_calendar",
                Kind.OWN,
                Show.CHANGED,
                words=preference_words,
                nothing=_PROVIDER_DEFAULT,
            ),
            Fact(
                f"{_PREFERENCES}.default_task_list_name",
                "card.label.default_task_list",
                Kind.OWN,
                Show.CHANGED,
                words=preference_words,
                nothing=_PROVIDER_DEFAULT,
            ),
            Fact(f"{_PREFERENCES}.signature", "card.label.signature", Kind.BLOCK, Show.CHANGED),
        ),
    ),
    "live_connector_preferences.update": View(
        nature=Nature.UPDATE,
        family="live",
        facts=(
            Fact(
                "live_connector_settings.expected.connector_type",
                "card.label.connector",
                Kind.OWN,
                words=connector_words,
            ),
            Fact(f"{_LIVE}.model", "card.label.model", show=Show.CHANGED),
            Fact(f"{_LIVE}.voice", "card.label.voice", show=Show.CHANGED),
            Fact(f"{_LIVE}.thinking_level", "card.label.thinking_level", show=Show.CHANGED),
            Fact(
                f"{_LIVE}.idle_timeout_seconds",
                "card.label.idle_timeout",
                Kind.OWN,
                Show.CHANGED,
                words=seconds_words,
            ),
            Fact(
                f"{_LIVE}.session_max_minutes",
                "card.label.session_max",
                Kind.OWN,
                Show.CHANGED,
                words=minutes_words,
            ),
            Fact(
                f"{_LIVE}.session_budget_eur",
                "card.label.session_budget",
                Kind.OWN,
                Show.CHANGED,
                words=budget_words,
                nothing=_NO_CEILING,
            ),
        ),
        consequences=(_NEXT_SESSIONS,),
    ),
    "live_preferences.update": View(
        nature=Nature.UPDATE,
        family="live",
        facts=(
            Fact(
                f"{_REFLEXES}.interruptions", "card.label.interruptions", Kind.OPTION, Show.CHANGED
            ),
            Fact(
                f"{_REFLEXES}.end_of_speech",
                "card.label.end_of_speech",
                Kind.CHOICE,
                Show.CHANGED,
                "live.end_of_speech",
            ),
            Fact(
                f"{_REFLEXES}.result_delivery",
                "card.label.result_delivery",
                Kind.CHOICE,
                Show.CHANGED,
                "live.result_delivery",
            ),
        ),
        consequences=(_NEXT_SESSIONS,),
    ),
}
