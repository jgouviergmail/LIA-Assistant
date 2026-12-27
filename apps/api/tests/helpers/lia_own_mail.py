"""LIA's mailbox for an account, as the shared port answers it in a test.

The listers of the person's mailbox ask ``shared/lia_own_mail`` which address is LIA's;
its owner installs the reader at startup, which no unit test runs. A test that needs an
account WITH a mailbox for LIA installs its own reader here, for its duration.
"""

from __future__ import annotations

from uuid import UUID

import pytest

from src.domains.shared import lia_own_mail

#: A fictional mailbox for LIA, shared by the suites that need one.
LIA_MAILBOX = "lia.assistant@example.org"


def install_lia_addresses(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> list[UUID]:
    """Give every account these addresses as its mailbox for LIA, until the test ends.

    Args:
        monkeypatch: The test's patcher (the port is restored with it).
        *addresses: The addresses of the mailbox; none for an account that has no mailbox.

    Returns:
        The accounts the port was asked about, in order: a trigger reads it once.
    """
    asked: list[UUID] = []

    async def reader(user_id: UUID) -> frozenset[str]:
        asked.append(user_id)
        return frozenset(addresses)

    monkeypatch.setattr(lia_own_mail, "_reader", reader)
    return asked


def from_lia(message: dict[str, object], *, to: str = "me@example.org") -> dict[str, object]:
    """The message as LIA's own mailbox would have sent it to the person."""
    return {**message, "from": f"LIA <{LIA_MAILBOX}>", "to": to}


def to_lia_alone(
    message: dict[str, object], *, sender: str = "me@example.org"
) -> dict[str, object]:
    """The message as the person sent it to LIA's mailbox and to nobody else."""
    return {**message, "from": sender, "to": LIA_MAILBOX, "labelIds": ["SENT"]}
