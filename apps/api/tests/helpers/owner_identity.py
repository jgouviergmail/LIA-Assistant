"""Who the person is, for unit tests: never read from a database (ADR-412).

The readers that hand a model the person's records read the identity on a session of
their own, through ``load_owner_identity`` or, for work kept under it,
``require_owner_identity``; a unit test installs the identity it means instead, on the
module that reads it.
"""

from __future__ import annotations

from types import ModuleType
from uuid import UUID

import pytest

from src.infrastructure.owner_identity import OwnerIdentity

#: A fictional person, whose own address and number the tests' records may carry.
FICTIONAL_OWNER = OwnerIdentity.build(
    full_name="Robin Fictional",
    login_email="robin@example.test",
    account_addresses=("robin.work@example.test",),
    phone_number="+33612345678",
    phone_verified=True,
)


#: The doors a module reads the identity through on a session of its own.
_DOORS = ("load_owner_identity", "require_owner_identity")


def install_owner_identity(
    monkeypatch: pytest.MonkeyPatch, module: ModuleType, identity: OwnerIdentity | None = None
) -> None:
    """Make ``module`` read ``identity`` (nobody known by default) without a database.

    Args:
        monkeypatch: The test's monkeypatch.
        module: The module whose identity doors are replaced, whichever it imports.
        identity: The identity it reads; the empty one when None.

    Raises:
        AssertionError: The module reads the identity through no door: the install
            would hold for nothing.
    """
    known = identity if identity is not None else OwnerIdentity.empty()

    async def read(user_id: UUID) -> OwnerIdentity:
        return known

    doors = [door for door in _DOORS if hasattr(module, door)]
    assert doors, f"{module.__name__} reads who the person is through no door"
    for door in doors:
        monkeypatch.setattr(module, door, read)
