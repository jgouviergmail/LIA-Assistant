"""What a host's kit says of itself (``info``), as the API reads it (ADR-408).

The kit (``infrastructure/claude-cli/host``, ``lia_ops.gate``) is the one
producer of this answer; this module is its one reader. An answer of another
shape is not read in part: the administration is told the host did not speak
the protocol.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class _Read(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class SelfTestRecord(_Read):
    """The last self-test a host remembers."""

    passed: bool = Field(description="Whether every rule held.")
    checks: dict[str, bool] = Field(default_factory=dict, description="Each rule, by name.")
    not_attempted: tuple[str, ...] = Field(
        default=(), description="The canaries the model never tried."
    )
    cli_version: str | None = Field(default=None, description="The CLI it was run on.")
    kit: str | None = Field(default=None, description="The kit that ran it, by fingerprint.")
    error_code: str | None = Field(default=None, description="Why its own run failed.")
    at: datetime | None = Field(default=None, description="When it was run.")


class HardRule(_Read):
    """A rule of the kit that no approval lifts."""

    id: str = Field(description="The rule's identifier.")
    why: str = Field(default="", description="Its reason, in the kit's technical English.")


class PublishedPolicy(_Read):
    """What the kit publishes of its policy: the rules, never their expressions."""

    read_allow: tuple[str, ...] = Field(
        default=(),
        description="What runs with no approval: the programs the kit's read judge reads.",
    )
    hard: tuple[HardRule, ...] = Field(default=(), description="What no approval lifts.")


class HostInfo(_Read):
    """A kit's answer to ``info``."""

    protocol: int = Field(description="The protocol the kit speaks.")
    kit: str | None = Field(default=None, description="The installed kit, by fingerprint.")
    cli_version: str | None = Field(default=None, description="The CLI installed on the host.")
    pinned_cli_version: str | None = Field(
        default=None, description="The CLI version the kit was measured on."
    )
    selftest: SelfTestRecord | None = Field(default=None, description="The last self-test.")
    ready: bool = Field(
        default=False, description="Whether this kit passed its self-test on this CLI."
    )
    busy: bool = Field(default=False, description="Whether a run or an update holds the host.")
    policy: PublishedPolicy = Field(
        default_factory=PublishedPolicy, description="The policy the kit enforces."
    )


def read_info(answer: Mapping[str, Any]) -> HostInfo | None:
    """A kit's ``info`` answer, or None when it is not one the API can read."""
    try:
        return HostInfo.model_validate(dict(answer))
    except ValidationError:
        return None


__all__ = ["HardRule", "HostInfo", "PublishedPolicy", "SelfTestRecord", "read_info"]
