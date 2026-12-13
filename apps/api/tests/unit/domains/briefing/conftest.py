"""Conftest for the Briefing domain unit tests.

Imports all SQLAlchemy models so cross-domain relationships resolve at module load, and
reads who the person is from no database (ADR-412).
"""

import pytest

from src.domains.briefing import fetchers
from src.infrastructure.database.registry import import_all_models
from tests.helpers.owner_identity import install_owner_identity

import_all_models()


@pytest.fixture(autouse=True)
def _no_owner_identity_from_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """The mail card reads the person's identity; a unit test installs the one it means."""
    install_owner_identity(monkeypatch, fetchers)
