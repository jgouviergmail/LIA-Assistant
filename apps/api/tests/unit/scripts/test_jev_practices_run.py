"""A kept answer stands for a trial only while the trial still asks the same thing.

The campaign resumes from the rows on disk. Before rows carried what they asked, a
question reworded in the product was silently answered by the rows of its former wording
(met on 2026-12-15, the day two criteria of the engine choice changed).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from scripts.jev_practices.experiments import mode_limits
from scripts.jev_practices.run import asked, pending
from scripts.jev_practices.trial import Trial, noul
from src.domains.agents.services.analysis.jev_execution_mode import shape_questions

pytestmark = pytest.mark.unit

TRIAL = Trial(
    exp="demo",
    case="c01",
    split="calibration",
    variant="current",
    state={"request": "my 3 latest files"},
    specs={"computed": noul("Is a figure worked out?", "A total.", "No figure.")},
)


def _kept(trial: Trial, draw: int, **changes: Any) -> dict[str, Any]:
    row = {"case": trial.case, "variant": trial.variant, "draw": draw, "asked": asked(trial)}
    return {**row, **changes}


def test_an_answered_trial_is_not_asked_again_and_a_missing_draw_is() -> None:
    assert pending([TRIAL], 2, [_kept(TRIAL, 0)]) == [(TRIAL, 1)]


def test_a_reworded_question_is_asked_afresh() -> None:
    reworded = replace(
        TRIAL, specs={"computed": noul("Is a figure worked out?", "A total.", "A limit.")}
    )
    assert pending([reworded], 1, [_kept(TRIAL, 0)]) == [(reworded, 0)]


def test_another_state_is_asked_afresh() -> None:
    moved = replace(TRIAL, state={"request": "my 2 next reminders"})
    assert pending([moved], 1, [_kept(TRIAL, 0)]) == [(moved, 0)]


def test_the_engine_choice_record_freezes_what_the_prompt_files_ship() -> None:
    """A shape question reworded without its measure leaves the record comparing nothing."""
    shipped = {key: question.model_dump() for key, question in shape_questions().items()}

    assert mode_limits.reworded(shipped, mode_limits.FROZEN) == shipped
    assert mode_limits.previous(shipped) != shipped


def test_a_row_kept_before_the_digest_is_trusted_and_a_failed_one_is_not() -> None:
    legacy = {"case": TRIAL.case, "variant": TRIAL.variant, "draw": 0}
    assert pending([TRIAL], 1, [legacy]) == []
    assert pending([TRIAL], 1, [_kept(TRIAL, 0, error="timeout")]) == [(TRIAL, 0)]
