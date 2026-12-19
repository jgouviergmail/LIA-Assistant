"""A story about to be told, against what was already told: the shipped request, replayed.

The corpus of ``scripts/interests/story_repeat_corpus.py`` (``calibration``, then the
``holdout`` written after the wording and the margin were fixed), each case built by the
observation's own functions exactly as its production-door bench builds it
(``scripts/interests/measure_story_repeat.py``): one story a request, one Noul.

This experiment keeps the RAW probability of several draws, so the same states answer
under two model versions (``run.py --model``).
"""

from __future__ import annotations

from scripts.jev_practices.trial import Trial


async def trials() -> list[Trial]:
    """Every corpus story, under the Noul the observation asks."""
    from scripts.interests.measure_story_repeat import noul_cases

    return [
        Trial(
            exp="story_repeat",
            case=case.case_id,
            split=case.split,
            variant="current",
            state=dict(case.state),
            specs={case.question_key: case.question.model_dump()},
            gold={"repeat": case.present, "key": case.question_key},
            meta={"lang": case.lang},
        )
        for case in noul_cases()
    ]
