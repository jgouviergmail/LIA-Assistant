"""The registry entries the catalogue's rules were measured on.

The rules of the catalogue — which registry wins a field, what counts as retiring, what the
correction writes — are proven on REAL registry entries, read when each rule was written.
Those entries move: a registry drops a model, re-dates another, stops stating a budget. Read
from the vendored snapshot, every refresh of it turned the rule tests red for a reason that
was no defect (sixteen of them on 2026-12-24), and the snapshot went 123 days without one.

A rule test asks for :func:`measured_snapshot`, which points the loader at the snapshot its
examples were read on. What must judge TODAY's registries keeps reading the vendored one:
the freshness warning, the loader's own shape, and the guards of the code's defaults
(``tests/unit/test_no_deprecated_model_referenced_guard.py``).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.helpers.catalogue_snapshot import reading_measured_snapshot


@pytest.fixture
def measured_snapshot() -> Iterator[None]:
    """Read the registries as they were when the rules' examples were measured."""
    with reading_measured_snapshot():
        yield
