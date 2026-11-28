"""The real account-export invalidation owner, installed for a privacy transaction test."""

from collections.abc import Iterator
from contextlib import contextmanager

from src.domains.account_export.gateway import SavedAccountExports
from src.infrastructure.account_exports import configure_account_exports


@contextmanager
def native_account_exports() -> Iterator[None]:
    """Keep the real database boundary; restore the previously installed adapter."""
    previous = configure_account_exports(SavedAccountExports())
    try:
        yield
    finally:
        configure_account_exports(previous)
