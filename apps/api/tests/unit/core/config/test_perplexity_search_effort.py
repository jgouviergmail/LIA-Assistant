"""The depth a Perplexity search runs at, and the Sonar model ids it replaces.

The vendor's Agent API takes an effort level where its Sonar API took a model id (migration
guide read on 2026-12-24). The setting changed its meaning, so it changed its name; an
instance configured before the migration still names a Sonar model under the retired key,
and keeps the depth it chose with nothing to edit.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config.connectors import ConnectorsSettings
from src.core.constants import (
    PERPLEXITY_EFFORT_LEVELS,
    PERPLEXITY_SEARCH_EFFORT_DEFAULT,
    PERPLEXITY_SONAR_EFFORTS,
)

pytestmark = pytest.mark.unit

NEW_KEY = "PERPLEXITY_SEARCH_EFFORT"
RETIRED_KEY = "PERPLEXITY_SEARCH_MODEL"


def _effort(monkeypatch: pytest.MonkeyPatch, **environment: str) -> str:
    """The effort an instance resolves from its environment alone."""
    for key in (NEW_KEY, RETIRED_KEY):
        monkeypatch.delenv(key, raising=False)
    for key, value in environment.items():
        monkeypatch.setenv(key, value)
    return ConnectorsSettings(_env_file=None).perplexity_search_effort


def test_a_search_runs_at_the_default_when_nothing_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _effort(monkeypatch) == PERPLEXITY_SEARCH_EFFORT_DEFAULT
    assert PERPLEXITY_SEARCH_EFFORT_DEFAULT in PERPLEXITY_EFFORT_LEVELS


@pytest.mark.parametrize("level", PERPLEXITY_EFFORT_LEVELS)
def test_every_effort_level_is_accepted(monkeypatch: pytest.MonkeyPatch, level: str) -> None:
    assert _effort(monkeypatch, **{NEW_KEY: level}) == level


def test_a_pinned_version_of_a_level_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    """The vendor serves ``<level>@<version>``: the level is checked, the version is its own."""
    assert _effort(monkeypatch, **{NEW_KEY: "low@2026-10-01"}) == "low@2026-10-01"


@pytest.mark.parametrize("key", [NEW_KEY, RETIRED_KEY])
def test_a_key_left_empty_is_the_default(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    """A template line left blank asks for nothing in particular: it never stops a start."""
    assert _effort(monkeypatch, **{key: "  "}) == PERPLEXITY_SEARCH_EFFORT_DEFAULT


@pytest.mark.parametrize("unknown", ["hihg", "fast@", "@latest", "gpt-anything"])
def test_a_level_the_vendor_does_not_serve_refuses_the_boot(
    monkeypatch: pytest.MonkeyPatch, unknown: str
) -> None:
    """Every search would be refused by the vendor: said once, at start, with the levels."""
    with pytest.raises(ValidationError, match="fast"):
        _effort(monkeypatch, **{NEW_KEY: unknown})


def test_the_vendor_s_table_is_the_one_written_here() -> None:
    """Read on the migration guide (2026-12-24): each Sonar model and what replaces it."""
    assert PERPLEXITY_SONAR_EFFORTS == {
        "sonar": "fast",
        "sonar-pro": "fast",
        "sonar-reasoning-pro": "low",
        "sonar-deep-research": "high",
    }
    assert set(PERPLEXITY_SONAR_EFFORTS.values()) <= set(PERPLEXITY_EFFORT_LEVELS)


@pytest.mark.parametrize(("sonar", "effort"), sorted(PERPLEXITY_SONAR_EFFORTS.items()))
def test_an_instance_still_naming_a_sonar_model_keeps_the_depth_it_chose(
    monkeypatch: pytest.MonkeyPatch, sonar: str, effort: str
) -> None:
    assert _effort(monkeypatch, **{RETIRED_KEY: sonar}) == effort


def test_a_sonar_model_the_vendor_already_removed_runs_at_the_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No table names it: a search connector's old value never stops an instance."""
    assert _effort(monkeypatch, **{RETIRED_KEY: "sonar-reasoning"}) == (
        PERPLEXITY_SEARCH_EFFORT_DEFAULT
    )


def test_the_new_key_wins_over_the_retired_one(monkeypatch: pytest.MonkeyPatch) -> None:
    chosen = _effort(monkeypatch, **{NEW_KEY: "medium", RETIRED_KEY: "sonar-deep-research"})

    assert chosen == "medium"
