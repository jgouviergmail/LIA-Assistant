"""Install the real native export invalidation owner for privacy transactions."""

from collections.abc import Iterator

import pytest

from tests.helpers.account_exports import native_account_exports


@pytest.fixture(autouse=True)
def native_export_gateway() -> Iterator[None]:
    """Keep the real database boundary; restore the previously installed adapter."""
    with native_account_exports():
        yield
