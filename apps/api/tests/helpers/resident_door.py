"""The resident's port over a test's double (``infrastructure/resident/assistant_gateway``)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import fields
from typing import Any

from src.infrastructure.resident.assistant_gateway import (
    ResidentAssistantGateway,
    configure_resident_gateway,
)


def gateway_of(double: object) -> ResidentAssistantGateway:
    """The port a double stands for: what it defines is its own, anything else refuses.

    Args:
        double: An object whose methods carry the port's names.

    Returns:
        The port. Asking it for something the double does not define fails the test: a
        double never answers for a call its author did not think of.
    """

    def of(name: str) -> Any:
        own = getattr(double, name, None)
        if own is not None:
            return own

        async def unexpected(*_: Any) -> Any:
            raise AssertionError(f"this test's door was not expected to be asked to {name}")

        return unexpected

    return ResidentAssistantGateway(
        **{one.name: of(one.name) for one in fields(ResidentAssistantGateway)}
    )


@contextmanager
def door_installed(double: object) -> Iterator[None]:
    """Install a double's port for a block, then give back what was installed.

    Args:
        double: An object whose methods carry the port's names.

    Yields:
        Nothing.
    """
    previous = configure_resident_gateway(gateway_of(double))
    try:
        yield
    finally:
        configure_resident_gateway(previous)


__all__ = ["door_installed", "gateway_of"]
