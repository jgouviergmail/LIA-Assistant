"""The model catalogue as a test declares it: what ``ModelCapabilitiesCache`` answers.

The runtime reads a model's capabilities from the catalogue rows the cache loaded at boot;
a unit test has no database, so it declares the rows it needs and the cache answers them
for the test's duration (``monkeypatch`` restores the previous state).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import pytest

from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache
from src.infrastructure.llm.model_profiles import ModelProfile


def declare_catalogue_vision(
    monkeypatch: pytest.MonkeyPatch,
    *,
    seeing: Iterable[str] = (),
    blind: Iterable[str] = (),
) -> None:
    """Make the catalogue know ``seeing`` as taking images and ``blind`` as not.

    Any other model is unknown to it, as a model with no active row is.

    Args:
        monkeypatch: The test's patcher, which restores the cache after the test.
        seeing: Models whose row says ``supports_vision``.
        blind: Models whose row says it does not.
    """
    profiles = {name: ModelProfile(model_id=name, supports_vision=True) for name in seeing}
    profiles.update({name: ModelProfile(model_id=name, supports_vision=False) for name in blind})
    monkeypatch.setattr(ModelCapabilitiesCache, "_cache", profiles)
    monkeypatch.setattr(ModelCapabilitiesCache, "_discovered", {})


def declare_rows_vision(
    monkeypatch: pytest.MonkeyPatch,
    rows: Iterable[Mapping[str, Any]],
    *,
    seeing: Iterable[str] = (),
    blind: Iterable[str] = (),
) -> None:
    """Make the catalogue hold ``rows`` -- a migration's ``CATALOGUE_ROWS`` -- as they say.

    Args:
        monkeypatch: The test's patcher, which restores the cache after the test.
        rows: Catalogue rows, each with ``model_name`` and ``supports_vision``.
        seeing: More models whose row says ``supports_vision``.
        blind: More models whose row says it does not.
    """
    held = list(rows)
    declare_catalogue_vision(
        monkeypatch,
        seeing=[*(str(r["model_name"]) for r in held if r["supports_vision"]), *seeing],
        blind=[*(str(r["model_name"]) for r in held if not r["supports_vision"]), *blind],
    )
