"""Focus sessions and Theatre rehearsals are kept until the person deletes them.

Owner rule (2026-11-18): nothing purges a session or a rehearsal on a clock.
The two retention settings stay for a deployment that makes a shorter promise:
``0`` — the default — keeps a record until its owner deletes it, a positive
value is a deadline, and nothing in between a second and a minute is accepted.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core import constants
from src.core.config.focus import FocusSettings
from src.core.config.training import TrainingSettings

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _no_ambient_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """The defaults under test are the code's, not this machine's environment."""
    monkeypatch.delenv("FOCUS_RESUME_SECONDS", raising=False)
    monkeypatch.delenv("TRAINING_RETENTION_SECONDS", raising=False)


def test_the_default_keeps_both_until_the_person_deletes() -> None:
    assert constants.FOCUS_RESUME_SECONDS == 0
    assert constants.TRAINING_RETENTION_SECONDS == 0
    assert FocusSettings(_env_file=None).focus_resume_seconds == 0  # type: ignore[call-arg]
    assert TrainingSettings(_env_file=None).training_retention_seconds == 0  # type: ignore[call-arg]


@pytest.mark.parametrize("seconds", [60, 3600, constants.FOCUS_RETENTION_MAX_SECONDS])
def test_a_deployment_may_still_promise_a_deadline_for_focus(seconds: int) -> None:
    assert FocusSettings(focus_resume_seconds=seconds).focus_resume_seconds == seconds


@pytest.mark.parametrize("seconds", [-1, 1, 59, constants.FOCUS_RETENTION_MAX_SECONDS + 1])
def test_focus_refuses_a_retention_that_is_neither_kept_nor_a_real_deadline(seconds: int) -> None:
    with pytest.raises(ValidationError):
        FocusSettings(focus_resume_seconds=seconds)


@pytest.mark.parametrize("seconds", [60, 3600, constants.TRAINING_RETENTION_MAX_SECONDS])
def test_a_deployment_may_still_promise_a_deadline_for_rehearsals(seconds: int) -> None:
    assert (
        TrainingSettings(training_retention_seconds=seconds).training_retention_seconds == seconds
    )


@pytest.mark.parametrize("seconds", [-1, 1, 59, constants.TRAINING_RETENTION_MAX_SECONDS + 1])
def test_rehearsals_refuse_a_retention_that_is_neither_kept_nor_a_real_deadline(
    seconds: int,
) -> None:
    with pytest.raises(ValidationError):
        TrainingSettings(training_retention_seconds=seconds)
