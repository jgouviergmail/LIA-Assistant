"""Read the model registries as they were on a day the tests were measured.

The catalogue's rules are proven on REAL registry entries, and those entries move with every
refresh of the vendored snapshot. A test of a rule reads the snapshot its examples were
measured on; one helper points the loader at it for the unit tests and for the ones that run
the correction on a real PostgreSQL.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.infrastructure.llm import output_cap
from src.infrastructure.llm.catalogue import registry_match, snapshot_loader

#: The snapshot fetched on 2026-08-23, which the rules' examples were read on.
MEASURED_SNAPSHOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "llm_catalogue" / "snapshot_2026-08-23.json"
)


def _forget_what_was_read() -> None:
    """Drop everything the process computed from a snapshot it no longer reads."""
    snapshot_loader._raw.cache_clear()
    registry_match._litellm_by_bare_name.cache_clear()
    output_cap.registry_states_output_cap.cache_clear()


@contextmanager
def reading_measured_snapshot() -> Iterator[None]:
    """Read the registries as they were when the rules' examples were measured."""
    vendored = snapshot_loader.SNAPSHOT_PATH
    snapshot_loader.SNAPSHOT_PATH = MEASURED_SNAPSHOT
    _forget_what_was_read()
    try:
        yield
    finally:
        snapshot_loader.SNAPSHOT_PATH = vendored
        _forget_what_was_read()
