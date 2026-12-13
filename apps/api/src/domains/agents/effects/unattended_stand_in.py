"""The seam through which the person's grants answer a routine's draft (ADR-418 C1-c).

The effect gate (``effects/runtime``) is imported by every tool module, and what reads the
grants for a routine's draft reads a tool's output — the tools' own package. Fetched by the
gate, it would close an import cycle through the tools; so it is OFFERED: the
implementation (``effects/standing_unattended``) installs itself here at import, the boot
imports it and refuses to start when it is missing (``assert_unattended_stand_in_installed``),
and the gate calls the seam (``stood_in_or_refused``), which knows nothing of grants.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.domains.agents.effects.gate import GateDecision


class UnattendedStandIn(Protocol):
    """Builds a refused routine draft its grants cover; None when they cannot answer."""

    async def __call__(
        self,
        tool_name: str,
        policy: str | None,
        decision: GateDecision,
        build: Callable[[], Awaitable[Any]],
    ) -> Any | None: ...


_INSTALLED: list[UnattendedStandIn] = []


def install_unattended_stand_in(stand_in: UnattendedStandIn) -> None:
    """Offer the implementation; a second installation replaces the first.

    Args:
        stand_in: What answers a refused routine draft by the grants.
    """
    _INSTALLED[:] = [stand_in]


def assert_unattended_stand_in_installed(expected: UnattendedStandIn) -> None:
    """Refuse the boot when the seam does not hold the implementation it should.

    Args:
        expected: The implementation the boot imported.

    Raises:
        AssertionError: When nothing, or something else, was installed.
    """
    if not _INSTALLED or _INSTALLED[0] is not expected:
        raise AssertionError(
            "The unattended stand-in is not the grants' own: "
            "src.domains.agents.effects.standing_unattended installs it at import (ADR-418)."
        )


async def stand_in_unattended(
    tool_name: str,
    policy: str | None,
    decision: GateDecision,
    build: Callable[[], Awaitable[Any]],
) -> Any | None:
    """Let the installed implementation answer a refused routine draft.

    Args:
        tool_name: The tool the gate refused.
        policy: Its declared policy.
        decision: The gate's refusal.
        build: Runs the tool as a draft tool runs.

    Returns:
        The tool's output when the grants answer; None when nothing is installed or the
        grants cannot answer — the gate then refuses as before.
    """
    if not _INSTALLED:
        return None
    return await _INSTALLED[0](tool_name, policy, decision, build)


async def stood_in_or_refused(
    tool_name: str,
    policy: str | None,
    decision: GateDecision,
    build: Callable[[], Awaitable[Any]],
    refuse: Callable[[], Awaitable[Any]],
) -> Any:
    """The grants' answer to a refused routine draft when they give one, else the refusal.

    Args:
        tool_name: The tool the gate refused.
        policy: Its declared policy.
        decision: The gate's refusal.
        build: Runs the tool as a draft tool runs.
        refuse: The gate's own refusal, recorded and answered as before.

    Returns:
        The tool's output, its drafts stamped; else whatever the refusal answers.
    """
    stood = await stand_in_unattended(tool_name, policy, decision, build)
    return stood if stood is not None else await refuse()
