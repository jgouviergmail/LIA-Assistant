"""What the Operations screen sends and receives (ADR-408).

A host is named, never located: its address, its account and its key files stay
in the deployment's declaration. A credential goes in and never comes out. A
failure is a bounded code beside its sentence in the administrator's language —
the one table the chat's late messages read too (``core.i18n_devops``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr

from src.core.constants import (
    DEVOPS_CLI_VERSION_PATTERN,
    DEVOPS_CREDENTIAL_MAX_CHARS,
    DEVOPS_CREDENTIAL_MIN_CHARS,
    DEVOPS_CREDENTIAL_PATTERN,
)
from src.domains.devops.admin_service import CliUpdateState, SelfTestState
from src.domains.devops.credentials import CredentialKind, CredentialSource
from src.domains.devops.recovery import OperatorClose
from src.domains.devops.verdict import CommandEnd


class DeclaredServerResponse(BaseModel):
    """A host the deployment declares, as the screen names it."""

    name: str = Field(description="The name the administrator and the assistant call it by.")
    description: str = Field(description="What the host is.")
    transport: Literal["ssh", "local"] = Field(description="How its gate is reached.")


class CredentialRuleResponse(BaseModel):
    """What a credential is held to, published to the form that asks for it."""

    min_chars: int = Field(description="Its minimum length.")
    max_chars: int = Field(description="Its maximum length.")
    pattern: str = Field(description="The characters it is made of, as a regular expression.")


class CredentialResponse(BaseModel):
    """The state of what the CLI authenticates with. Never its value."""

    configured: bool = Field(description="Whether runs have a credential to start with.")
    kind: CredentialKind | None = Field(description="A subscription token or an API key.")
    source: CredentialSource | None = Field(
        description="An administrator's setting, or the deployment's environment."
    )
    usable: bool = Field(description="Whether a host's kit can carry it.")
    updated_at: datetime | None = Field(description="When an administrator set it.")


class WaitingResponse(BaseModel):
    """What waits in the journal, counted from its rows."""

    open: int = Field(description="The runs no verdict closed yet.")
    oldest_open_seconds: float = Field(description="How long the oldest of them has been open.")
    untold: int = Field(description="The closed runs whose outcome reached nobody yet.")


class OverviewResponse(BaseModel):
    """What is declared and set. No host was asked to build it."""

    servers: list[DeclaredServerResponse] = Field(description="The declared hosts, in order.")
    declaration_defect: str | None = Field(
        description="Why the declaration was set aside, as a code; null when it is usable."
    )
    defect_fields: list[str] = Field(description="The names of the fields at fault.")
    credential: CredentialResponse = Field(description="The credential's state.")
    credential_rule: CredentialRuleResponse = Field(description="What a credential is held to.")
    waiting: WaitingResponse = Field(description="What waits in the journal.")
    host_act_wait_seconds: float = Field(
        description=(
            "How long a request that acts on a host (a self-test, an update) may take "
            "before it answers: the page waits that long, plus its own margin."
        )
    )


class SelfTestRecordResponse(BaseModel):
    """The last self-test a host remembers."""

    passed: bool = Field(description="Whether every rule held.")
    checks: dict[str, bool] = Field(description="Each rule, by name.")
    not_attempted: list[str] = Field(description="The canaries the model never tried.")
    cli_version: str | None = Field(description="The CLI it was run on.")
    error_code: str | None = Field(description="Why its own run failed, as a code.")
    reason: str | None = Field(description="That code's sentence, in the reader's language.")
    at: datetime | None = Field(description="When it was run.")


class HardRuleResponse(BaseModel):
    """A rule of the kit that no approval lifts."""

    rule: str = Field(description="The rule's identifier.")
    reason: str = Field(description="Why it refuses, in the reader's language.")


class HostResponse(BaseModel):
    """What a host's kit says of itself, or why it could not be read."""

    server: str = Field(description="The host's name.")
    error_code: str | None = Field(description="Why the host could not be read, as a code.")
    reason: str | None = Field(description="That code's sentence, in the reader's language.")
    kit: str | None = Field(description="The installed kit, by fingerprint.")
    cli_version: str | None = Field(description="The CLI installed on the host.")
    pinned_cli_version: str | None = Field(description="The CLI version the kit was measured on.")
    ready: bool = Field(description="Whether this kit passed its self-test on this CLI.")
    busy: bool = Field(description="Whether a run or an update holds the host.")
    selftest: SelfTestRecordResponse | None = Field(description="The last self-test.")
    read_rules: list[str] = Field(description="What runs with no approval.")
    hard_rules: list[HardRuleResponse] = Field(description="What no approval lifts.")


class CredentialUpdate(BaseModel):
    """A credential an administrator sets. Its shape is checked by the route, so a
    refusal never quotes the value back."""

    kind: CredentialKind = Field(description="A subscription token or an API key.")
    value: SecretStr = Field(
        description=(
            f"The secret: {DEVOPS_CREDENTIAL_MIN_CHARS} to {DEVOPS_CREDENTIAL_MAX_CHARS} "
            f"characters among {DEVOPS_CREDENTIAL_PATTERN}."
        )
    )


class SelfTestResponse(BaseModel):
    """What a self-test asked from the screen came to."""

    state: SelfTestState = Field(description="Passed, failed, or still running on the host.")
    error_code: str | None = Field(description="Why it failed, as a code.")
    reason: str | None = Field(description="That code's sentence, in the reader's language.")
    run_id: UUID | None = Field(description="Its run in the journal.")
    checks: dict[str, bool] = Field(description="Each rule, by name.")
    not_attempted: list[str] = Field(description="The canaries the model never tried.")


class CliUpdateRequest(BaseModel):
    """An update of the CLI on a host."""

    version: str | None = Field(
        default=None,
        pattern=rf"^(?:{DEVOPS_CLI_VERSION_PATTERN})$",
        description="The version to install; the newest when absent.",
    )


class CliUpdateResponse(BaseModel):
    """What an update of the CLI came to."""

    state: CliUpdateState = Field(description="Updated, failed, or not known yet.")
    error_code: str | None = Field(description="Why it failed, as a code.")
    reason: str | None = Field(description="That code's sentence, in the reader's language.")
    before: str | None = Field(description="The CLI version before.")
    after: str | None = Field(description="The CLI version after.")
    detail: str = Field(description="The CLI's own last words about its update.")


class RunLineResponse(BaseModel):
    """One run in the journal's list: facts, never its words."""

    id: UUID = Field(description="The run.")
    server: str = Field(description="The host it ran on.")
    kind: str = Field(description="What it was for: inspect, act or selftest.")
    status: str = Field(description="Where it stands.")
    error_code: str | None = Field(description="Why it failed, as a code.")
    reason: str | None = Field(description="That code's sentence, in the reader's language.")
    commands_count: int = Field(description="How many commands it attempted.")
    denied_count: int = Field(description="How many were refused.")
    duration_ms: int | None = Field(description="Its wall-clock time on the host.")
    created_at: datetime = Field(description="When it was asked.")
    ended_at: datetime | None = Field(description="When it was closed.")
    followed: bool = Field(description="Whether a worker holds it.")
    told: bool = Field(description="Whether its outcome reached the person who asked.")


class RunPageResponse(BaseModel):
    """A page of the journal, newest first."""

    items: list[RunLineResponse] = Field(description="The page's runs.")
    total: int = Field(description="The exact count of what the page was taken from.")
    page: int = Field(description="The page served, 1-indexed.")
    page_size: int = Field(description="Its size.")
    total_pages: int = Field(description="How many pages the total makes.")


class CommandResponse(BaseModel):
    """One command a run attempted."""

    command: str = Field(description="The command, as the CLI typed it.")
    description: str = Field(description="What the CLI said it was for.")
    outcome: CommandEnd = Field(description="How it ended.")


class DeniedCommandResponse(BaseModel):
    """One command a run was refused."""

    command: str = Field(description="The command, as the CLI typed it.")
    description: str = Field(description="What the CLI said it was for.")
    approvable: bool = Field(description="Whether an approval of this exact text would run it.")
    rule: str | None = Field(description="The rule that refused it.")
    reason: str | None = Field(description="Why, in the reader's language.")


class RunDetailResponse(RunLineResponse):
    """One run opened: its facts and its words."""

    task: str = Field(description="What was asked.")
    session_id: UUID | None = Field(description="The CLI session, which a later run may resume.")
    cli_version: str | None = Field(description="The CLI that ran.")
    model: str | None = Field(description="The model that ran.")
    content_unreadable: bool = Field(
        description="Whether its stored words could not be read by this version."
    )
    report: str = Field(description="The CLI's final words.")
    commands: list[CommandResponse] = Field(description="Every command it tried.")
    denied: list[DeniedCommandResponse] = Field(description="The refused ones.")
    refused_tools: list[str] = Field(description="Refused tools that were no command.")
    stderr_tail: str = Field(description="The CLI's last words on stderr.")
    selftest_checks: dict[str, bool] | None = Field(
        description="A self-test's measurement, each rule by name."
    )


class RunCloseResponse(BaseModel):
    """What an administrator's decision to close an open run came to."""

    outcome: OperatorClose = Field(description="Closed, abandoned, running, followed or not open.")


__all__ = [
    "CliUpdateRequest",
    "CliUpdateResponse",
    "CommandResponse",
    "CredentialResponse",
    "CredentialRuleResponse",
    "CredentialUpdate",
    "DeclaredServerResponse",
    "DeniedCommandResponse",
    "HardRuleResponse",
    "HostResponse",
    "OverviewResponse",
    "RunCloseResponse",
    "RunDetailResponse",
    "RunLineResponse",
    "RunPageResponse",
    "SelfTestRecordResponse",
    "SelfTestResponse",
    "WaitingResponse",
]
