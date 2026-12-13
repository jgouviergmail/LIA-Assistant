"""
Operations settings: the Claude CLI as an administrator's intermediary on a host (ADR-408).

An administrator asks, from the chat, for an inspection or an action on a host of the
deployment. LIA hands it to Claude Code CLI, which runs ON that host under the
operations kit installed there (``infrastructure/claude-cli/host``): the kit owns the
command policy, the run and its verdict. LIA reaches the kit through its gate.

``DEVOPS_SERVERS`` is a JSON array, one object per host. An entry of another shape
sets the whole value aside, and the defect is shown in the administration
(``domains.devops.servers``):

  - name: str — what the administrator and the assistant call the host ("prod")
  - description: str — what the host is, for the assistant
  - transport: "ssh" (default) | "local"
  - ssh: host, port (default 22), username — the kit's operations account —,
    client_key_path — LIA's private key — and host_key_path — the host's PINNED public
    key; both files are written on the host by the kit's installer
  - local (development): command — the command that starts the gate

A run is bounded by its wall clock (``devops_command_timeout``), enforced on the host.
"""

from __future__ import annotations

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings

from src.core.constants import (
    DEVOPS_CLAUDE_EFFORT_DEFAULT,
    DEVOPS_CLAUDE_MODEL_DEFAULT,
    DEVOPS_CLAUDE_TOOL_TIMEOUT_SECONDS_DEFAULT,
    DEVOPS_DEFAULT_COMMAND_TIMEOUT,
    DEVOPS_GATE_TIMEOUT_SECONDS_DEFAULT,
    DEVOPS_RATE_LIMIT_CALLS_DEFAULT,
    DEVOPS_RATE_LIMIT_WINDOW_SECONDS_DEFAULT,
    DEVOPS_RECOVERY_INTERVAL_SECONDS_DEFAULT,
    DEVOPS_RUN_TIMEOUT_MAX_SECONDS,
    DEVOPS_RUN_TIMEOUT_MIN_SECONDS,
    DEVOPS_SELFTEST_MODEL_DEFAULT,
    DevOpsClaudeEffort,
)


class DevOpsSettings(BaseSettings):
    """Settings of operations runs (the Claude CLI on a host)."""

    devops_enabled: bool = Field(
        default=True,
        description="Enable the operations tools and the recovery of their runs.",
    )
    devops_servers: str = Field(
        default="[]",
        description=(
            "JSON array of the hosts an administrator can operate: name, description, "
            "transport, and how the host's gate is reached (see the module docstring)."
        ),
    )
    devops_claude_model: str = Field(
        default=DEVOPS_CLAUDE_MODEL_DEFAULT,
        min_length=1,
        description=(
            "Model every Claude CLI run is started with (`--model`): a full model "
            "name or a CLI alias. Sent explicitly so the run does not depend on "
            "the CLI account's own default."
        ),
    )
    devops_claude_effort: DevOpsClaudeEffort = Field(
        default=DEVOPS_CLAUDE_EFFORT_DEFAULT,
        description=(
            "Reasoning effort every Claude CLI run is started with (`--effort`), "
            "on the CLI's own ladder."
        ),
    )
    devops_gate_timeout_seconds: float = Field(
        default=DEVOPS_GATE_TIMEOUT_SECONDS_DEFAULT,
        ge=5.0,
        le=120.0,
        description=(
            "How long a connection to a host's operations gate, and a verb that gives one "
            "answer, may take. A run is not bounded by it: see `devops_command_timeout`."
        ),
    )
    devops_command_timeout: int = Field(
        default=DEVOPS_DEFAULT_COMMAND_TIMEOUT,
        ge=DEVOPS_RUN_TIMEOUT_MIN_SECONDS,
        le=DEVOPS_RUN_TIMEOUT_MAX_SECONDS,
        description=(
            "Wall clock of one Claude CLI run, enforced on the host by the operations kit "
            "(which stops the CLI and everything it started when it is reached)."
        ),
    )
    devops_recovery_interval_seconds: int = Field(
        default=DEVOPS_RECOVERY_INTERVAL_SECONDS_DEFAULT,
        ge=5,
        le=300,
        description=(
            "How often the scheduler's leader closes the operations runs nobody follows any "
            "more (their follower stopped waiting, or died) and tells their outcome."
        ),
    )
    devops_selftest_model: str = Field(
        default=DEVOPS_SELFTEST_MODEL_DEFAULT,
        min_length=1,
        description=(
            "Model the kit's self-test runs on (`--model`): four canary commands that prove "
            "the kit's rules hold on a host. A small model is enough."
        ),
    )
    claude_code_oauth_token: SecretStr | None = Field(
        default=None,
        description=(
            "The Claude CLI's own long-lived subscription token (`claude setup-token`), sent "
            "to a host with each run and never stored there. The credential an administrator "
            "sets from the application overrides it."
        ),
    )
    devops_rate_limit_calls: int = Field(
        default=DEVOPS_RATE_LIMIT_CALLS_DEFAULT,
        ge=1,
        le=50,
        description=(
            "Max calls of each operations tool per user per window. Anti-runaway ceiling: "
            "each inspection is a paid Claude CLI run on a real host. A run lasts up to a few "
            "minutes, so the default cannot hinder normal sequential use."
        ),
    )
    devops_rate_limit_window: int = Field(
        default=DEVOPS_RATE_LIMIT_WINDOW_SECONDS_DEFAULT,
        ge=10,
        le=3600,
        description="Rate limit window (seconds) of the operations tools.",
    )
    devops_claude_tool_timeout_seconds: float = Field(
        default=DEVOPS_CLAUDE_TOOL_TIMEOUT_SECONDS_DEFAULT,
        ge=30.0,
        le=900.0,
        description=(
            "Wall clock (seconds) the executor gives one step of an operations tool. The "
            "inspection follows its run for that long, less a margin, then hands it over: "
            "the run goes on, on the host, up to `devops_command_timeout`, and its answer is "
            "told in the discussion when it ends."
        ),
    )
