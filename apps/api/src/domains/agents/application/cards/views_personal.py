"""The cards of the personal data operations: SMS, the phone, health, home, devices (ADR-410).

Each is named as its settings screen names it (« Accès de l'assistant »,
« Comment LIA mène tes appels », « Nombre de pas »). What no row shows is said:
what the assistant may read, what a blocked sender loses, a token's secret shown
once, a number to verify again, measurements that keep arriving.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.engine import choice_words
from src.domains.agents.application.cards.model import (
    CardContext,
    Condition,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_it_is,
    said_when_nothing,
    said_when_positive,
    said_when_set,
)
from src.domains.agents.application.cards.shared import PERMANENT
from src.domains.agents.display.icons import Icons

__all__ = ["PERSONAL_VIEWS", "health_kind_words", "home_words"]

_SMS_PREFERENCES: Final = "sms_preferences"
_SENDER: Final = "sms_sender_block"
_SMS_DELETED: Final = "sms_messages_to_delete"
_SMS_TOKEN: Final = "ingestion_token_to_create"
_SMS_REVOKED: Final = "ingestion_token_to_revoke"
_NUMBER: Final = "phone_number"
_PHONE: Final = "phone_preferences.values"
_SAMPLES: Final = "health_samples_to_delete"
_HEALTH_TOKEN: Final = "health_token_to_create"
_HEALTH_REVOKED: Final = "health_token_to_revoke"
_HOME: Final = "home_location"
_LAST_POSITION: Final = "last_known_location"
_DEVICE: Final = "notification_device_to_remove"

#: What a kind nobody chose stands for (``Fact.nothing``): every kind.
_EVERY_KIND: Final = "all"
#: What an absent home stands for (``Fact.nothing``): no address.
_NO_HOME: Final = "none"

_THE_ACT: Final = "the act itself: the title names it"
_SHOWN_ONCE: Final = Consequence("card.note.token_shown_once")


def health_kind_words(value: object, context: CardContext) -> str:
    """A kind of measurement as the dashboard names it; none chosen: every kind."""
    if value == _EVERY_KIND:
        return context.labels["card.word.all_kinds"]
    return choice_words("health.kind", value, context)


def home_words(value: object, context: CardContext) -> str:
    """A home address as written; none: « Aucune »."""
    if value == _NO_HOME:
        return context.labels["card.word.no_home"]
    if not isinstance(value, str):
        raise ValueError("A home address that is not a text")
    return value


def _unreadable_and(*, cleared: bool) -> Condition:
    """A stored number nobody can read, the command clearing it — or replacing it.

    Its row cannot say it (« rien » is no unreadable number), so a note does.
    """

    def condition(held: bool, value: object) -> bool:
        if not isinstance(value, Mapping):
            return False
        expected = value.get("expected")
        values = expected.get("values") if isinstance(expected, Mapping) else None
        unreadable = isinstance(values, Mapping) and values.get("number_status") == "unreadable"
        return unreadable and (value.get("number") is None) is cleared

    return condition


def _revoked_token(root: str, name_label: str) -> View:
    """A token revoked: its name and age, and what its revocation stops."""
    return View(
        nature=Nature.RUN,
        family=_FAMILY_OF[root],
        facts=(
            Fact(f"{root}.label", name_label),
            Fact(f"{root}.created_at", "card.label.created_on", Kind.MOMENT),
        ),
        hidden={f"{root}.revoked": _THE_ACT},
        consequences=(
            Consequence("card.note.token_sends_refused", f"{root}.revoked_at", said_when_nothing),
            Consequence("card.note.already_revoked", f"{root}.revoked_at", said_when_set),
        ),
    )


_FAMILY_OF: Final[Mapping[str, str]] = {_SMS_REVOKED: "sms", _HEALTH_REVOKED: "health"}

PERSONAL_VIEWS: Final[Mapping[str, View]] = {
    "sms_preferences.update": View(
        nature=Nature.UPDATE,
        family="sms",
        facts=(
            Fact(
                f"{_SMS_PREFERENCES}.assistant_enabled",
                "card.label.assistant_access",
                show=Show.CHANGED,
            ),
            Fact(
                f"{_SMS_PREFERENCES}.ingestion_enabled",
                "card.label.accept_new_sms",
                show=Show.CHANGED,
            ),
        ),
        consequences=(
            Consequence(
                "card.note.assistant_reads_sms",
                f"{_SMS_PREFERENCES}.assistant_enabled",
                changed_only=True,
            ),
        ),
    ),
    "sms_sender_block.update": View(
        nature=Nature.UPDATE,
        family="sms",
        facts=(
            Fact(f"{_SENDER}.sender", "card.label.sms_sender", show=Show.ALWAYS, icon=Icons.SMS),
            Fact(f"{_SENDER}.blocked", "card.label.blocked", show=Show.ALWAYS),
        ),
        consequences=(
            Consequence("card.note.sender_sms_ignored", f"{_SENDER}.blocked", changed_only=True),
        ),
    ),
    "sms_messages.delete": View(
        nature=Nature.DELETE,
        family="sms",
        facts=(
            Fact(f"{_SMS_DELETED}.count", "card.label.messages", Kind.COUNT),
            Fact(f"{_SMS_DELETED}.from_ts", "card.label.period_from", Kind.MOMENT),
            Fact(f"{_SMS_DELETED}.to_ts", "card.label.period_until", Kind.MOMENT),
        ),
        consequences=(
            Consequence("card.note.all_sms_deleted", f"{_SMS_DELETED}.all_messages"),
            PERMANENT,
            Consequence("card.note.hosted_exports_invalidated"),
        ),
    ),
    "sms_token.create": View(
        nature=Nature.CREATE,
        family="sms",
        facts=(Fact(f"{_SMS_TOKEN}.label", "card.label.source_name"),),
        consequences=(_SHOWN_ONCE,),
    ),
    "sms_token.revoke": _revoked_token(_SMS_REVOKED, "card.label.source_name"),
    "phone_number.update": View(
        nature=Nature.UPDATE,
        family="phone",
        facts=(
            # Never the stored verification beside it: a NEW number is not verified
            # (``PhoneNumberCommandValues.public_values``), which the note says.
            Fact(
                f"{_NUMBER}.number", "card.label.phone_number", show=Show.ALWAYS, icon=Icons.PHONE
            ),
        ),
        consequences=(
            Consequence(
                "card.note.lia_cannot_call",
                f"{_NUMBER}.number",
                said_when_nothing,
                changed_only=True,
            ),
            Consequence(
                "card.note.number_to_verify", f"{_NUMBER}.number", said_when_set, changed_only=True
            ),
            Consequence(
                "card.note.stored_number_unreadable_cleared", _NUMBER, _unreadable_and(cleared=True)
            ),
            Consequence(
                "card.note.stored_number_unreadable_replaced",
                _NUMBER,
                _unreadable_and(cleared=False),
            ),
        ),
    ),
    "phone_preferences.update": View(
        nature=Nature.UPDATE,
        family="phone",
        facts=(
            Fact(
                f"{_PHONE}.call_mode",
                "card.label.call_mode",
                Kind.CHOICE,
                Show.CHANGED,
                choices="phone.call_mode",
            ),
            Fact(f"{_PHONE}.rich_context_enabled", "card.label.rich_context", show=Show.CHANGED),
            Fact(
                f"{_PHONE}.disabled_domains",
                "card.label.domains_off",
                Kind.CHOICE,
                Show.CHANGED,
                choices="phone.domain",
            ),
        ),
        consequences=(Consequence("card.note.applies_to_next_calls"),),
    ),
    "health_samples.delete": View(
        nature=Nature.DELETE,
        family="health",
        facts=(
            Fact(
                f"{_SAMPLES}.kind",
                "card.label.health_kind",
                Kind.OWN,
                words=health_kind_words,
                nothing=_EVERY_KIND,
            ),
            Fact(f"{_SAMPLES}.samples", "card.label.samples", Kind.COUNT),
        ),
        consequences=(
            Consequence(
                PERMANENT.label, f"{_SAMPLES}.samples", said_when_positive, icon=PERMANENT.icon
            ),
            Consequence("card.note.health_tokens_stay", f"{_SAMPLES}.samples", said_when_positive),
            Consequence(
                "card.note.no_measurement_matches", f"{_SAMPLES}.samples", said_when_it_is(0)
            ),
        ),
    ),
    "health_token.create": View(
        nature=Nature.CREATE,
        family="health",
        facts=(Fact(f"{_HEALTH_TOKEN}.label", "card.label.name"),),
        consequences=(_SHOWN_ONCE,),
    ),
    "health_token.revoke": _revoked_token(_HEALTH_REVOKED, "card.label.name"),
    "home_location.update": View(
        nature=Nature.UPDATE,
        family="home",
        facts=(
            Fact(
                f"{_HOME}.address",
                "card.label.home_address",
                Kind.OWN,
                Show.ALWAYS,
                words=home_words,
                nothing=_NO_HOME,
                icon=Icons.LOCATION,
            ),
        ),
        hidden={
            f"{_HOME}.lat": "the coordinates the address stands at",
            f"{_HOME}.lon": "the coordinates the address stands at",
            _LAST_POSITION: "said by the sentence below",
        },
        consequences=(
            Consequence(
                "card.note.last_position_forgotten",
                _LAST_POSITION,
                said_when_nothing,
                changed_only=True,
            ),
        ),
    ),
    "notification_device.remove": View(
        nature=Nature.DELETE,
        family="device",
        facts=(
            Fact(f"{_DEVICE}.device_name", "card.label.device"),
            Fact(
                f"{_DEVICE}.device_type",
                "card.label.device_type",
                Kind.CHOICE,
                choices="device_type",
            ),
            Fact(f"{_DEVICE}.created_at", "card.label.registered_on", Kind.MOMENT),
        ),
        consequences=(Consequence("card.note.notification_permission_stays"),),
    ),
}
