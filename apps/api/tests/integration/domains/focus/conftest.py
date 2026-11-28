"""Install the native export privacy owner used by Focus lifecycle transactions."""

from collections.abc import Iterator

import pytest

from src.domains.account_export.gateway import SavedAccountExports
from src.infrastructure.account_exports import configure_account_exports


@pytest.fixture(autouse=True)
def native_export_gateway() -> Iterator[None]:
    """Use the same adapter as startup and restore its previous owner after the test."""
    previous = configure_account_exports(SavedAccountExports())
    try:
        yield
    finally:
        configure_account_exports(previous)
