"""Core installer data model (ADR-215, B01/B10/B13).

Stdlib-only (Python >= 3.10): these types are shared by the questionnaire,
artifact generation, state, and deploy orchestration. Enums use
``class Name(str, Enum)`` — never ``enum.StrEnum`` — to keep 3.10 support.

The provider tuples below are the WIZARD's copies of the derived post-seed
current-core provider set (B10-bis) and of the optional keys the bootstrap
accepts. The wizard cannot import backend code, so the backend test
``test_installer_wizard_backend_alignment.py`` pins both tuples (and the
password-rule mirror) to the live backend declarations — drift turns CI red.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

#: Languages the WIZARD itself speaks (terminal prompts).
WIZARD_LANGUAGES: tuple[str, ...] = ("en", "fr")

#: Languages the APPLICATION supports (User.language backend-canonical codes).
APP_LANGUAGES: tuple[str, ...] = ("fr", "en", "es", "de", "it", "zh-CN")

#: Wizard copy of ``required_current_core_provider_ids()`` — see module doc.
REQUIRED_PROVIDER_IDS: tuple[str, ...] = ("anthropic", "deepseek")

#: Wizard copy of ``OPTIONAL_INSTALL_PROVIDER_IDS``: keys asked but skippable.
OPTIONAL_PROVIDER_IDS: tuple[str, ...] = ("gemini",)


class InstallMode(str, Enum):
    """How application images are obtained."""

    LOCAL = "local"
    PREBUILT = "prebuilt"


class Exposure(str, Enum):
    """How the installation is reached."""

    LAN = "lan"
    PROXY = "proxy"
    CADDY = "caddy"


class VerifyOutcome(str, Enum):
    """Advisory provider-key verification result (never blocks installs)."""

    VALID = "valid"
    INVALID = "invalid"
    UNVERIFIED = "unverified"


class QuestionKind(str, Enum):
    """Input widget class for one question."""

    CHOICE = "choice"
    TEXT = "text"
    BOOL = "bool"
    SECRET = "secret"


@dataclass(frozen=True)
class PasswordRules:
    """Wizard-side mirror of the backend password policy (pre-check only).

    The backend ``validate_password_strict`` remains the single authority at
    bootstrap; this mirror exists so an operator learns about a hopeless
    password at the prompt instead of after the stack is up.
    """

    min_length: int = 10
    max_length: int = 128
    min_uppercase: int = 2
    min_digits: int = 2
    min_special: int = 2
    special_chars: str = "!@#$%^&*()_+-=[]{}|;':\",./<>?`~"


PASSWORD_RULES = PasswordRules()


@dataclass(frozen=True)
class Question:
    """One declarative questionnaire entry.

    Attributes:
        key: Canonical answer key (also the ``--answers`` file key and the
            stable ``[key]`` prompt prefix).
        kind: Input widget class.
        message_id: i18n prompt id (must exist in every wizard language).
        secret: True routes the answer through ``getpass_fn`` and keeps it
            out of ``PublicAnswers``/state.
        choices: Allowed values for CHOICE questions.
        default: Value used when the operator answers with an empty line.
        validator: Optional shape pre-check for the raw string value.
        applies: Optional predicate on already-collected answers; an
            inapplicable question is silently skipped.
        message_args: Static interpolation pairs for the prompt message.
        optional: An empty answer is accepted and means "skipped"; a
            non-interactive answers file may leave the key out.
        env_only: Private input consumed at environment generation, never
            re-prompted when resuming database bootstrap.
        distinct_from: Earlier answers this one must differ from, ignoring
            case — a name one proxy serves beside the others.
    """

    key: str
    kind: QuestionKind
    message_id: str
    secret: bool = False
    choices: tuple[str, ...] = ()
    default: str | None = None
    validator: Callable[[str], bool] | None = None
    applies: Callable[[Mapping[str, Any]], bool] | None = None
    message_args: tuple[tuple[str, str], ...] = ()
    optional: bool = False
    env_only: bool = False
    distinct_from: tuple[str, ...] = ()

    def applies_to(self, answers: Mapping[str, Any]) -> bool:
        """Whether this question is asked given the answers so far."""
        return self.applies is None or self.applies(answers)


@dataclass(frozen=True)
class PublicAnswers:
    """Every non-secret installation choice (persisted in installer state)."""

    language: str
    mode: InstallMode
    exposure: Exposure
    admin_email: str
    admin_name: str
    default_language: str
    observability: bool
    skill_sandbox: bool
    server_host: str | None
    web_domain: str | None
    api_domain: str | None
    caddy_email: str | None
    manifest_path: Path | None
    # Self-diagnostics opt-in (ADR-247). Defaulted so older persisted states
    # deserialize unchanged; the wizard always asks explicitly.
    self_diagnostics: bool = False
    # Live voice mode opt-in (ADR-299): each person brings their own live
    # provider key, the instance only publishes the capability. Same default
    # rule as self-diagnostics.
    live_mode: bool = False
    # Radio is optional and incurs per-listener model/voice spend. A fresh
    # self-hosted installation offers it only after the operator opts in.
    personal_radio: bool = False
    # Instance availability only: each account opts in with its own Simli key.
    # Older answers/state files keep the feature disabled.
    speaking_avatar: bool = False
    # World is an instance ceiling; each participant still consents to presence.
    # Older answers and state files keep this optional surface disabled.
    world: bool = False
    # The instance's keyless web search (ADR-382): the `searxng` profile, for every
    # person with no search key of their own. The wizard offers it ON; an install
    # recorded before the question keeps what it runs until it is asked again.
    web_search: bool = False
    # The instance's own ntfy server (ADR-391): the `ntfy` profile, off unless the
    # operator asks. Its name of its own behind a proxy (None on a LAN, reached on
    # the host), and whether iPhones are woken through ntfy.sh — a privacy choice.
    ntfy_server: bool = False
    ntfy_domain: str | None = None
    ntfy_ios_relay: bool = False
    # Writing (ADR-398): an instance ceiling; each request to LIA is billed to the
    # person who made it. Older answers and state files keep it disabled.
    writing: bool = False
    # Personal growth: Focus (ADR-392), the Theatre and the Language Quarter
    # (ADR-396), private spaces whose voice runs on each person's own key.
    personal_growth: bool = False
    # Media (ADR-401): the TV guide needs no key; its cinema needs the instance's
    # TMDB key, a separate private answer.
    media: bool = False
    # News (ADR-402): each person's chosen sources, read in their language; no
    # instance credential, each paid act billed to its person.
    news: bool = False
    # LIA's own mailbox (ADR-427): an instance ceiling; each person may connect a Gmail
    # account created for LIA through the instance's Google OAuth client, configured
    # after installation like the Google connectors. Older answers keep it disabled.
    lia_mailbox: bool = False
    # Composio (ADR-413): a capability ceiling only — each person connects their
    # own Composio key; no instance key and no Compose service.
    composio: bool = False
    # External access (ADR-420): each person's devices reach LIA in plain text,
    # each with a key of its own; the routes mount only when the operator offers it.
    external_access: bool = False
    # Audio Direct (ADR-424): a device of the person's own (the LIA companion) holds
    # their Live direct session with a key of its own; asked only when external access
    # and Live are both offered, and opens nothing without them.
    external_audio_direct: bool = False


@dataclass(frozen=True)
class SecretAnswers:
    """Private inputs: LLM keys use stdin; Maps, Turnstile and TMDB settings enter only private .env."""

    admin_password: str
    provider_keys: Mapping[str, str]
    maps_settings: Mapping[str, str] = field(default_factory=dict, repr=False)
    turnstile_settings: Mapping[str, str] = field(default_factory=dict, repr=False)
    media_settings: Mapping[str, str] = field(default_factory=dict, repr=False)


@dataclass
class IOAdapter:
    """Injected terminal I/O so every flow is testable without a TTY."""

    input_fn: Callable[[str], str]
    getpass_fn: Callable[[str], str]
    print_fn: Callable[[str], None]


class UrlOpener(Protocol):
    """Injected ``urllib``-style opener (hermetic tests, fake providers)."""

    def __call__(self, request: Any, *, timeout: float) -> Any: ...


class Clock(Protocol):
    """Injected time source for readiness waits."""

    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


@dataclass(frozen=True)
class HostPathRequirement:
    """One host path the installer must prepare before Compose runs."""

    path: Path
    kind: str  # "dir" | "file"
    mode: int | None = None


@dataclass(frozen=True)
class ComposeInvocation:
    """The exact Compose file/profile selection for one installation."""

    files: tuple[Path, ...]
    profiles: tuple[str, ...] = ()
    mode: InstallMode = InstallMode.LOCAL
    project_name: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)

    def prefix(self) -> list[str]:
        """``docker compose`` argv prefix; every ``-f`` is its own element."""
        argv = ["docker", "compose"]
        if self.project_name:
            argv += ["-p", self.project_name]
        for file in self.files:
            argv += ["-f", str(file)]
        for profile in self.profiles:
            argv += ["--profile", profile]
        return argv
