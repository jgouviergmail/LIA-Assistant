"""The observation wire is scoped, versioned and honest about absent facts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.core.debug_observation import ObservationEvent

pytestmark = pytest.mark.unit
CORPUS = Path(__file__).parents[2] / "fixtures" / "debug_observation.json"


def test_shared_corpus_round_trips_every_field() -> None:
    for raw in json.loads(CORPUS.read_text(encoding="utf-8")):
        event = ObservationEvent.model_validate(raw)
        assert json.loads(event.model_dump_json()) == raw


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("conversation_revision", -1),
        ("sequence", 0),
        ("conversation_id", "wrong"),
        ("observed_at", "2026-12-03T10:00:00"),
        ("kind", "invented"),
        ("elapsed_ms", -1),
        ("sequence", True),
        ("schema_version", True),
        ("elapsed_ms", "0"),
    ],
)
def test_unreadable_coordinates_never_become_another_runs_event(field: str, value: object) -> None:
    raw = json.loads(CORPUS.read_text(encoding="utf-8"))[0]
    raw[field] = value
    with pytest.raises(ValidationError):
        ObservationEvent.model_validate(raw)


def test_unknown_duration_and_zero_duration_remain_distinct() -> None:
    raw = json.loads(CORPUS.read_text(encoding="utf-8"))[0]
    assert ObservationEvent.model_validate(raw).elapsed_ms is None
    raw["elapsed_ms"] = 0
    assert ObservationEvent.model_validate(raw).elapsed_ms == 0
