"""The draft executors as the product registers them, for the length of one test."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

from src.domains.agents.services.draft_executor_registry import ensure_executors_registered
from src.domains.agents.services.draft_executor_types import EXECUTOR_REGISTRY


@contextmanager
def real_draft_executors() -> Iterator[None]:
    """Install the product's own registration, whatever an earlier test left in the registry.

    The registry is given back AS IT STOOD, never emptied: ``ensure_executors_registered``
    reads a registry that holds anything as « already registered », and ``monkeypatch``
    undoes after the fixtures that used it. One executor it puts back into an emptied
    registry is then the whole registry for the rest of the process.

    Yields:
        Nothing: the registry holds every executor the product registers while the block runs.
    """
    with patch.dict(EXECUTOR_REGISTRY, clear=True):
        ensure_executors_registered()
        yield
