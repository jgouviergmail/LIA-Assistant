"""Declarative installer questionnaire (B10/B13).

Ordering is meaningful: the wizard language is asked first (it drives every
later prompt), exposure gates its conditional follow-ups, and secrets come
last so an operator can abort before typing anything sensitive.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any

from scripts.install.answers import (
    is_valid_domain,
    is_valid_email,
    is_valid_host,
    is_valid_password_shape,
)
from scripts.install.maps import valid_map_id, valid_maps_value
from scripts.install.media import valid_tmdb_value
from scripts.install.turnstile import valid_turnstile_value
from scripts.install.model import (
    APP_LANGUAGES,
    OPTIONAL_PROVIDER_IDS,
    PASSWORD_RULES,
    REQUIRED_PROVIDER_IDS,
    WIZARD_LANGUAGES,
    Exposure,
    PublicAnswers,
    Question,
    QuestionKind,
)


def _needs_lan(answers: Mapping[str, Any]) -> bool:
    return answers.get("exposure") is Exposure.LAN


def _needs_domains(answers: Mapping[str, Any]) -> bool:
    return answers.get("exposure") in (Exposure.PROXY, Exposure.CADDY)


def _needs_caddy(answers: Mapping[str, Any]) -> bool:
    return answers.get("exposure") is Exposure.CADDY


def _runs_ntfy(answers: Mapping[str, Any]) -> bool:
    return answers.get("ntfy_server") is True


def _needs_ntfy_domain(answers: Mapping[str, Any]) -> bool:
    return _runs_ntfy(answers) and _needs_domains(answers)


def _runs_media(answers: Mapping[str, Any]) -> bool:
    return bool(answers.get("media"))


def _offers_device_voice(answers: Mapping[str, Any]) -> bool:
    return answers.get("external_access") is True and answers.get("live_mode") is True


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def build_reconfiguration_questions(current: PublicAnswers) -> tuple[Question, ...]:
    """The questions a reconfiguration asks, each defaulting to the answer in force.

    Every non-secret choice but the administrator's identity: an operator who
    presses Enter keeps what runs. A follow-up a new exposure needs (domains
    after LAN, a host after a proxy) has no answer in force and is asked.

    Args:
        current: The installation's recorded answers.

    Returns:
        The questions, in the questionnaire's order.
    """
    in_force: dict[str, str | None] = {
        "wizard_language": current.language,
        "exposure": current.exposure.value,
        "server_host": current.server_host,
        "web_domain": current.web_domain,
        "api_domain": current.api_domain,
        "caddy_email": current.caddy_email,
        "default_language": current.default_language,
        "observability": _yes_no(current.observability),
        "self_diagnostics": _yes_no(current.self_diagnostics),
        "skill_sandbox": _yes_no(current.skill_sandbox),
        "live_mode": _yes_no(current.live_mode),
        "personal_radio": _yes_no(current.personal_radio),
        "speaking_avatar": _yes_no(current.speaking_avatar),
        "world": _yes_no(current.world),
        "writing": _yes_no(current.writing),
        "personal_growth": _yes_no(current.personal_growth),
        "media": _yes_no(current.media),
        "news": _yes_no(current.news),
        "lia_mailbox": _yes_no(current.lia_mailbox),
        "composio": _yes_no(current.composio),
        "external_access": _yes_no(current.external_access),
        "external_audio_direct": _yes_no(current.external_audio_direct),
        "web_search": _yes_no(current.web_search),
        "ntfy_server": _yes_no(current.ntfy_server),
        "ntfy_domain": current.ntfy_domain,
        "ntfy_ios_relay": _yes_no(current.ntfy_ios_relay),
    }
    return tuple(
        dataclasses.replace(question, default=in_force[question.key] or question.default)
        for question in build_questions()
        if question.key in in_force
    )


def build_env_changes_confirmation() -> Question:
    """Whether a reconfiguration may change the ``.env`` values it just listed.

    Defaults to ``no``: pressing Enter through a run that changed nothing must
    never replace a value edited by hand.

    Returns:
        The yes/no question.
    """
    return Question(
        key="apply_env_changes",
        kind=QuestionKind.BOOL,
        message_id="question.apply_env_changes",
        default="no",
    )


def build_questions() -> tuple[Question, ...]:
    """The complete ordered questionnaire (public first, secrets last)."""
    password_args = (
        ("min_length", str(PASSWORD_RULES.min_length)),
        ("min_uppercase", str(PASSWORD_RULES.min_uppercase)),
        ("min_digits", str(PASSWORD_RULES.min_digits)),
        ("min_special", str(PASSWORD_RULES.min_special)),
    )
    provider_questions = tuple(
        Question(
            key=f"provider_key_{provider}",
            kind=QuestionKind.SECRET,
            message_id="question.provider_key",
            secret=True,
            validator=lambda value: bool(value.strip()),
            message_args=(("provider", provider),),
        )
        for provider in REQUIRED_PROVIDER_IDS
    )
    # Asked, never required: memory recall, document, journal and interest
    # search run on the Gemini key, so an install that skips it is told in
    # the final report what it left degraded.
    optional_provider_questions = tuple(
        Question(
            key=f"provider_key_{provider}",
            kind=QuestionKind.SECRET,
            message_id=f"question.optional_provider_key.{provider}",
            secret=True,
            optional=True,
            validator=lambda value: bool(value.strip()),
        )
        for provider in OPTIONAL_PROVIDER_IDS
    )
    return (
        Question(
            key="wizard_language",
            kind=QuestionKind.CHOICE,
            message_id="question.wizard_language",
            choices=WIZARD_LANGUAGES,
            default="en",
        ),
        Question(
            key="exposure",
            kind=QuestionKind.CHOICE,
            message_id="question.exposure",
            choices=tuple(e.value for e in Exposure),
            default=Exposure.LAN.value,
        ),
        Question(
            key="server_host",
            kind=QuestionKind.TEXT,
            message_id="question.server_host",
            validator=is_valid_host,
            applies=_needs_lan,
        ),
        Question(
            key="web_domain",
            kind=QuestionKind.TEXT,
            message_id="question.web_domain",
            validator=is_valid_domain,
            applies=_needs_domains,
        ),
        # One proxy serves each name once: Caddy refuses to start on a name served
        # twice, and the operator's own proxy cannot route one name to two services.
        Question(
            key="api_domain",
            kind=QuestionKind.TEXT,
            message_id="question.api_domain",
            validator=is_valid_domain,
            applies=_needs_domains,
            distinct_from=("web_domain",),
        ),
        Question(
            key="caddy_email",
            kind=QuestionKind.TEXT,
            message_id="question.caddy_email",
            validator=is_valid_email,
            applies=_needs_caddy,
        ),
        Question(
            key="admin_email",
            kind=QuestionKind.TEXT,
            message_id="question.admin_email",
            validator=is_valid_email,
        ),
        Question(
            key="admin_name",
            kind=QuestionKind.TEXT,
            message_id="question.admin_name",
            default="Admin",
            validator=lambda value: bool(value.strip()),
        ),
        Question(
            key="default_language",
            kind=QuestionKind.CHOICE,
            message_id="question.default_language",
            choices=APP_LANGUAGES,
            default="en",
        ),
        Question(
            key="observability",
            kind=QuestionKind.BOOL,
            message_id="question.observability",
            default="no",
        ),
        Question(
            key="self_diagnostics",
            kind=QuestionKind.BOOL,
            message_id="question.self_diagnostics",
            default="no",
        ),
        Question(
            key="skill_sandbox",
            kind=QuestionKind.BOOL,
            message_id="question.skill_sandbox",
            default="no",
        ),
        Question(
            key="live_mode",
            kind=QuestionKind.BOOL,
            message_id="question.live_mode",
            default="no",
        ),
        Question(
            key="personal_radio",
            kind=QuestionKind.BOOL,
            message_id="question.personal_radio",
            default="no",
        ),
        Question(
            key="speaking_avatar",
            kind=QuestionKind.BOOL,
            message_id="question.speaking_avatar",
            default="no",
        ),
        Question(
            key="world",
            kind=QuestionKind.BOOL,
            message_id="question.world",
            default="no",
        ),
        # Writing (ADR-398), the personal growth spaces (ADR-392, ADR-396) and Media
        # (ADR-401): instance ceilings, off unless the operator offers them.
        Question(
            key="writing",
            kind=QuestionKind.BOOL,
            message_id="question.writing",
            default="no",
        ),
        Question(
            key="personal_growth",
            kind=QuestionKind.BOOL,
            message_id="question.personal_growth",
            default="no",
        ),
        Question(
            key="media",
            kind=QuestionKind.BOOL,
            message_id="question.media",
            default="no",
        ),
        # News (ADR-402): an instance ceiling, off unless the operator offers it.
        Question(
            key="news",
            kind=QuestionKind.BOOL,
            message_id="question.news",
            default="no",
        ),
        # LIA's own mailbox (ADR-427): an instance ceiling, off unless the operator offers it.
        Question(
            key="lia_mailbox",
            kind=QuestionKind.BOOL,
            message_id="question.lia_mailbox",
            default="no",
        ),
        # Composio (ADR-413): a ceiling only, each person brings their own key.
        Question(
            key="composio",
            kind=QuestionKind.BOOL,
            message_id="question.composio",
            default="no",
        ),
        # External access (ADR-420): off unless the operator offers it.
        Question(
            key="external_access",
            kind=QuestionKind.BOOL,
            message_id="question.external_access",
            default="no",
        ),
        # Audio Direct (ADR-424): the person's own device holds their Live direct
        # session with a key of its own; asked only beside external access and Live.
        Question(
            key="external_audio_direct",
            kind=QuestionKind.BOOL,
            message_id="question.external_audio_direct",
            default="no",
            applies=_offers_device_voice,
        ),
        # Offered ON (ADR-382): without it, a person with no search key of their
        # own finds no web link at all; a person's own key always wins.
        Question(
            key="web_search",
            kind=QuestionKind.BOOL,
            message_id="question.web_search",
            default="yes",
        ),
        # Off unless asked (ADR-391): a person can still subscribe through a public
        # server such as ntfy.sh. Behind a proxy the server needs a name of its own
        # (ntfy serves no sub-path), which the same proxy must not already serve.
        Question(
            key="ntfy_server",
            kind=QuestionKind.BOOL,
            message_id="question.ntfy_server",
            default="no",
        ),
        Question(
            key="ntfy_domain",
            kind=QuestionKind.TEXT,
            message_id="question.ntfy_domain",
            validator=is_valid_domain,
            applies=_needs_ntfy_domain,
            distinct_from=("web_domain", "api_domain"),
        ),
        # A privacy decision, left to the operator as PUSH_RELAY_URL is (ADR-246).
        Question(
            key="ntfy_ios_relay",
            kind=QuestionKind.BOOL,
            message_id="question.ntfy_ios_relay",
            default="no",
            applies=_runs_ntfy,
        ),
        Question(
            key="admin_password",
            kind=QuestionKind.SECRET,
            message_id="question.admin_password",
            secret=True,
            validator=is_valid_password_shape,
            message_args=password_args,
        ),
        *provider_questions,
        *optional_provider_questions,
        Question(
            key="maps_browser_key",
            kind=QuestionKind.SECRET,
            message_id="question.maps_browser_key",
            secret=True,
            env_only=True,
            optional=True,
            validator=valid_maps_value,
        ),
        Question(
            key="maps_map_id",
            kind=QuestionKind.SECRET,
            message_id="question.maps_map_id",
            secret=True,
            env_only=True,
            optional=True,
            validator=valid_map_id,
        ),
        # The anti-robot check on the password doors (ADR-364): an instance reached on
        # a public domain is the one scripts find; a LAN install is not asked.
        Question(
            key="turnstile_site_key",
            kind=QuestionKind.SECRET,
            message_id="question.turnstile_site_key",
            secret=True,
            env_only=True,
            optional=True,
            validator=valid_turnstile_value,
            applies=_needs_domains,
        ),
        Question(
            key="turnstile_secret_key",
            kind=QuestionKind.SECRET,
            message_id="question.turnstile_secret_key",
            secret=True,
            env_only=True,
            optional=True,
            validator=valid_turnstile_value,
            applies=_needs_domains,
        ),
        # Media's cinema (ADR-401): the instance's TMDB key, asked only when Media runs;
        # skipped, the TV guide works and the cinema says it is not configured.
        Question(
            key="tmdb_api_key",
            kind=QuestionKind.SECRET,
            message_id="question.tmdb_api_key",
            secret=True,
            env_only=True,
            optional=True,
            validator=valid_tmdb_value,
            applies=_runs_media,
        ),
    )
