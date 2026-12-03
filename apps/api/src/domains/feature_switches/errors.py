"""Typed fresh-admission refusals, retaining the existing HTTP authorization shape."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from src.core.exceptions import AuthorizationError

if TYPE_CHECKING:
    from src.domains.feature_switches.registry import PlatformCapability


class CapabilityAdmissionError(AuthorizationError):
    """A disabled capability or unavailable authority, never a provider failure."""

    def __init__(
        self,
        reason: Literal["CAPABILITY_DISABLED", "SERVICE_UNAVAILABLE"],
        capability: PlatformCapability | None = None,
    ) -> None:
        self.reason = reason
        self.capability = capability
        detail: dict[str, str] = {"error_code": reason}
        if capability is not None:
            detail["capability"] = capability.value
        super().__init__(
            detail=detail,
            error_code=reason,
            capability=capability.value if capability is not None else None,
        )
