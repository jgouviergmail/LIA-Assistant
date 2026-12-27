"""Answer collection and validation (B11/B13).

Public answers travel through ``input_fn``; secrets travel STRICTLY through
``getpass_fn`` and end up only in ``SecretAnswers``. Non-interactive runs
read one private answers file (mode 0o600 on POSIX), never prompt, and fail
with stable value-free codes.
"""

from __future__ import annotations

import dataclasses
import ipaddress
import os
import re
import stat
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.install.i18n import msg
from scripts.install.maps import validate_maps_settings
from scripts.install.media import validate_media_settings
from scripts.install.turnstile import validate_turnstile_settings
from scripts.install.model import (
    PASSWORD_RULES,
    Exposure,
    InstallMode,
    IOAdapter,
    PublicAnswers,
    Question,
    QuestionKind,
    SecretAnswers,
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?" r"(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$"
)
_TRUE_VALUES = frozenset({"yes", "y", "true", "1"})
_FALSE_VALUES = frozenset({"no", "n", "false", "0"})
_MAX_INTERACTIVE_ATTEMPTS = 10

#: Special-use TLDs (RFC 2606/6761) the backend's EmailStr also refuses. The
#: wizard must reject them at QUESTION time: the bootstrap gate would only
#: fire after acquire + start, a very expensive way to learn your admin
#: address can never log in (v1.30.1 qualification: `admin@smoke.invalid`
#: bootstrapped, then 422 on every login).
_SPECIAL_USE_TLDS = frozenset({"invalid", "example", "test", "localhost"})


class InstallInputError(ValueError):
    """Malformed or incomplete installer input (stable value-free code)."""


def is_valid_email(value: str) -> bool:
    """Shape pre-check only; the backend remains the authority."""
    candidate = value.strip()
    if not _EMAIL_RE.fullmatch(candidate):
        return False
    return candidate.rsplit(".", 1)[-1].lower() not in _SPECIAL_USE_TLDS


def is_valid_domain(value: str) -> bool:
    """Public DNS name with at least one dot (no scheme, port, or path)."""
    return bool(_DOMAIN_RE.fullmatch(value.strip().lower()))


def is_valid_host(value: str) -> bool:
    """LAN hostname or IP address literal a browser can open.

    A zoned IPv6 address (``fe80::1%eth0``) names an interface of this host
    alone: no browser accepts it in an address.
    """
    candidate = value.strip()
    try:
        return ipaddress.ip_address(candidate).version == 4 or "%" not in candidate
    except ValueError:
        return bool(_HOSTNAME_RE.fullmatch(candidate.lower()))


def is_valid_password_shape(value: str) -> bool:
    """Mirror of the backend password policy (pre-check, see PasswordRules)."""
    rules = PASSWORD_RULES
    if not rules.min_length <= len(value) <= rules.max_length:
        return False
    if sum(1 for c in value if c.isupper()) < rules.min_uppercase:
        return False
    if sum(1 for c in value if c.isdigit()) < rules.min_digits:
        return False
    return sum(1 for c in value if c in rules.special_chars) >= rules.min_special


def load_answers_file(path: Path) -> Mapping[str, str]:
    """Read the non-interactive answers file once (never copied).

    Raises:
        InstallInputError: ``answers_file_missing`` or, on POSIX when the
            file is group/world accessible, ``answers_file_not_private``.
    """
    if not path.is_file():
        raise InstallInputError("answers_file_missing")
    if os.name == "posix":
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            raise InstallInputError("answers_file_not_private")
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip()
    return values


def _parse(question: Question, raw: str, answers: Mapping[str, Any] | None = None) -> Any:
    """Convert a valid raw string to its typed value (None = invalid).

    An optional question answered with nothing is skipped: ``""``. A value that
    repeats an earlier answer it must differ from (``distinct_from``) is invalid.
    """
    value = raw.strip()
    if not value and question.default is not None:
        value = question.default
    if not value:
        return "" if question.optional else None
    if question.kind is QuestionKind.CHOICE:
        return value if value in question.choices else None
    if question.kind is QuestionKind.BOOL:
        lowered = value.lower()
        if lowered in _TRUE_VALUES:
            return True
        if lowered in _FALSE_VALUES:
            return False
        return None
    if question.validator is not None and not question.validator(value):
        return None
    if _repeats_an_earlier_answer(question, value, answers or {}):
        return None
    return value


def _repeats_an_earlier_answer(question: Question, value: str, answers: Mapping[str, Any]) -> bool:
    taken = {str(answers[key]).lower() for key in question.distinct_from if answers.get(key)}
    return value.lower() in taken


def _prompt(question: Question, language: str) -> str:
    """The prompt, showing what Enter keeps — for a reconfiguration, the answer in force."""
    text = msg(question.message_id, language, **dict(question.message_args))
    if question.default and not question.secret:
        return f"[{question.key}] {text} [{question.default}]: "
    return f"[{question.key}] {text}: "


def _ask_interactive(
    question: Question,
    io: IOAdapter,
    language: str,
    answers: Mapping[str, Any] | None = None,
) -> Any:
    read = io.getpass_fn if question.secret else io.input_fn
    for _attempt in range(_MAX_INTERACTIVE_ATTEMPTS):
        parsed = _parse(question, read(_prompt(question, language)), answers)
        if parsed is not None:
            return parsed
        io.print_fn(msg("error.invalid_value", language, key=question.key))
    raise InstallInputError(f"too_many_invalid_attempts:{question.key}")


def ask_yes_no(question: Question, *, io: IOAdapter, language: str) -> bool:
    """Ask one yes/no question interactively; an empty answer takes its default.

    Args:
        question: A ``BOOL`` question.
        io: Injected terminal I/O.
        language: The wizard language of the prompt.

    Returns:
        The answer.

    Raises:
        InstallInputError: ``too_many_invalid_attempts:<key>``.
    """
    return bool(_ask_interactive(question, io, language))


def collect_secret_answers(
    questions: Sequence[Question],
    *,
    io: IOAdapter,
    non_interactive: bool,
    answers_path: Path | None,
) -> SecretAnswers:
    """Collect ONLY the secret answers (resume-before-bootstrap re-prompt).

    Public answers come from the recorded state; a resume must ask exactly
    the ephemeral secrets and nothing else.
    """
    file_values: Mapping[str, str] | None = None
    if non_interactive:
        if answers_path is None:
            raise InstallInputError("missing_answers_file")
        file_values = load_answers_file(answers_path)
    collected: dict[str, Any] = {}
    for question in questions:
        if not question.secret or question.env_only:
            continue
        if file_values is not None:
            raw = file_values.get(question.key)
            if raw is None and question.optional:
                raw = ""
            if raw is None:
                raise InstallInputError(f"missing_answer:{question.key}")
            parsed = _parse(question, raw)
            if parsed is None:
                raise InstallInputError(f"invalid_answer:{question.key}")
        else:
            parsed = _ask_interactive(question, io, "en")
        collected[question.key] = parsed
    return SecretAnswers(
        admin_password=str(collected["admin_password"]),
        provider_keys=_provider_keys(collected),
        maps_settings=_maps_settings(collected),
        turnstile_settings=_turnstile_settings(collected),
        media_settings=_media_settings(collected),
    )


def _provider_keys(collected: Mapping[str, Any]) -> dict[str, str]:
    """The provider keys answered, an optional one left empty being no key."""
    return {
        key.removeprefix("provider_key_"): str(value)
        for key, value in collected.items()
        if key.startswith("provider_key_") and value
    }


def _maps_settings(collected: Mapping[str, Any]) -> dict[str, str]:
    try:
        return validate_maps_settings(
            {
                "GOOGLE_MAPS_BROWSER_API_KEY": str(collected.get("maps_browser_key", "")),
                "GOOGLE_MAPS_MAP_ID": str(collected.get("maps_map_id", "")),
            }
        )
    except ValueError as exc:
        raise InstallInputError(str(exc)) from None


def _turnstile_settings(collected: Mapping[str, Any]) -> dict[str, str]:
    try:
        return validate_turnstile_settings(
            {
                "TURNSTILE_SITE_KEY": str(collected.get("turnstile_site_key", "")),
                "TURNSTILE_SECRET_KEY": str(collected.get("turnstile_secret_key", "")),
            }
        )
    except ValueError as exc:
        raise InstallInputError(str(exc)) from None


def _media_settings(collected: Mapping[str, Any]) -> dict[str, str]:
    try:
        return validate_media_settings({"TMDB_API_KEY": str(collected.get("tmdb_api_key", ""))})
    except ValueError as exc:
        raise InstallInputError(str(exc)) from None


def collect_reconfiguration(
    questions: Sequence[Question],
    *,
    io: IOAdapter,
    current: PublicAnswers,
) -> PublicAnswers:
    """Ask the reconfiguration questions; the answers in force fill the rest.

    Interactive only (``--reconfigure`` refuses an answers file). Identity,
    mode and manifest are carried over untouched — the deploy step refuses
    any change to them.

    Args:
        questions: ``build_reconfiguration_questions(current)``.
        io: Injected terminal I/O.
        current: The installation's recorded answers.

    Returns:
        The candidate answers.
    """
    collected: dict[str, Any] = {}
    for question in questions:
        if not question.applies_to(collected):
            continue
        language = str(collected.get("wizard_language", current.language))
        parsed = _ask_interactive(question, io, language, collected)
        if question.key == "exposure":
            parsed = Exposure(str(parsed))
        collected[question.key] = parsed

    def _text(key: str) -> str | None:
        return str(collected[key]) if key in collected else None

    return dataclasses.replace(
        current,
        language=str(collected["wizard_language"]),
        exposure=collected["exposure"],
        default_language=str(collected["default_language"]),
        observability=bool(collected["observability"]),
        self_diagnostics=bool(collected["self_diagnostics"]),
        skill_sandbox=bool(collected["skill_sandbox"]),
        live_mode=bool(collected["live_mode"]),
        personal_radio=bool(collected["personal_radio"]),
        speaking_avatar=bool(collected["speaking_avatar"]),
        world=bool(collected["world"]),
        writing=bool(collected["writing"]),
        personal_growth=bool(collected["personal_growth"]),
        media=bool(collected["media"]),
        news=bool(collected["news"]),
        lia_mailbox=bool(collected.get("lia_mailbox", False)),
        composio=bool(collected["composio"]),
        external_access=bool(collected["external_access"]),
        external_audio_direct=bool(collected.get("external_audio_direct", False)),
        web_search=bool(collected["web_search"]),
        ntfy_server=bool(collected["ntfy_server"]),
        ntfy_domain=_text("ntfy_domain"),
        ntfy_ios_relay=bool(collected.get("ntfy_ios_relay", False)),
        server_host=_text("server_host"),
        web_domain=_text("web_domain"),
        api_domain=_text("api_domain"),
        caddy_email=_text("caddy_email"),
    )


def collect_answers(
    questions: Sequence[Question],
    *,
    io: IOAdapter,
    non_interactive: bool,
    answers_path: Path | None,
    mode: InstallMode,
    manifest_path: Path | None,
) -> tuple[PublicAnswers, SecretAnswers]:
    """Collect every applicable answer and split public from secret.

    Args:
        questions: The declarative questionnaire (``build_questions()``).
        io: Injected terminal I/O.
        non_interactive: Read everything from ``answers_path``; never prompt.
        answers_path: Private answers file (required when non-interactive).
        mode: Resolved install mode (CLI concern, not a question).
        manifest_path: Resolved manifest path for prebuilt mode.

    Returns:
        ``(PublicAnswers, SecretAnswers)``.

    Raises:
        InstallInputError: Stable value-free codes (``missing_answers_file``,
            ``missing_answer:<key>``, ``invalid_answer:<key>``, ...).
    """
    file_values: Mapping[str, str] | None = None
    if non_interactive:
        if answers_path is None:
            raise InstallInputError("missing_answers_file")
        file_values = load_answers_file(answers_path)

    collected: dict[str, Any] = {}
    for question in questions:
        if not question.applies_to(collected):
            continue
        if file_values is not None:
            raw = file_values.get(question.key)
            if raw is None and question.default is not None:
                raw = question.default
            if raw is None and question.optional:
                raw = ""
            if raw is None:
                raise InstallInputError(f"missing_answer:{question.key}")
            parsed = _parse(question, raw, collected)
            if parsed is None:
                raise InstallInputError(f"invalid_answer:{question.key}")
        else:
            language = str(collected.get("wizard_language", "en"))
            parsed = _ask_interactive(question, io, language, collected)
        if question.key == "exposure":
            parsed = Exposure(str(parsed))
        collected[question.key] = parsed

    provider_keys = _provider_keys(collected)
    public = PublicAnswers(
        language=str(collected["wizard_language"]),
        mode=mode,
        exposure=collected["exposure"],
        admin_email=str(collected["admin_email"]),
        admin_name=str(collected["admin_name"]),
        default_language=str(collected["default_language"]),
        observability=bool(collected["observability"]),
        self_diagnostics=bool(collected.get("self_diagnostics", False)),
        live_mode=bool(collected.get("live_mode", False)),
        personal_radio=bool(collected.get("personal_radio", False)),
        speaking_avatar=bool(collected.get("speaking_avatar", False)),
        world=bool(collected.get("world", False)),
        writing=bool(collected.get("writing", False)),
        personal_growth=bool(collected.get("personal_growth", False)),
        media=bool(collected.get("media", False)),
        news=bool(collected.get("news", False)),
        lia_mailbox=bool(collected.get("lia_mailbox", False)),
        composio=bool(collected.get("composio", False)),
        external_access=bool(collected.get("external_access", False)),
        external_audio_direct=bool(collected.get("external_audio_direct", False)),
        # Always asked, so an answers file without it holds the default (on).
        web_search=bool(collected["web_search"]),
        # Always asked too, its default off; the follow-ups only when it runs.
        ntfy_server=bool(collected["ntfy_server"]),
        ntfy_domain=(str(collected["ntfy_domain"]) if "ntfy_domain" in collected else None),
        ntfy_ios_relay=bool(collected.get("ntfy_ios_relay", False)),
        skill_sandbox=bool(collected["skill_sandbox"]),
        server_host=(str(collected["server_host"]) if "server_host" in collected else None),
        web_domain=(str(collected["web_domain"]) if "web_domain" in collected else None),
        api_domain=(str(collected["api_domain"]) if "api_domain" in collected else None),
        caddy_email=(str(collected["caddy_email"]) if "caddy_email" in collected else None),
        manifest_path=manifest_path,
    )
    secrets = SecretAnswers(
        admin_password=str(collected["admin_password"]),
        provider_keys=provider_keys,
        maps_settings=_maps_settings(collected),
        turnstile_settings=_turnstile_settings(collected),
        media_settings=_media_settings(collected),
    )
    return public, secrets
