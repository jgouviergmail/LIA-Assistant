"""Measure the « story already told » observation on its corpus (ADR-325).

Asked through the production door, on the PROOF account, with the question and the state
the observation itself builds (``domains/interests/story_repeat.py``)::

    python -m scripts.interests.measure_story_repeat --dry-run
    python -m scripts.interests.measure_story_repeat --split calibration --draws 5
    python -m scripts.interests.measure_story_repeat --split holdout --draws 5

Run inside a one-off container of the API image, which holds the configuration and the
tariffs. What the report says: ``scripts/jev_qualification.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from src.infrastructure.database.registry import import_all_models

import_all_models()

from scripts.interests.story_repeat_corpus import (  # noqa: E402
    ACCEPTANCE,
    STORY_CASES,
    StoryCase,
)
from scripts.jev_qualification import NoulCase, main_for  # noqa: E402
from src.domains.interests.stories import InterestStory, interest_story  # noqa: E402
from src.domains.interests.story_repeat import (  # noqa: E402
    USAGE,
    repeat_questions,
    repeat_state,
)

_FOUND_AT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


def _story(case: StoryCase) -> InterestStory:
    """The case's story, as a search would have filed it."""
    story = interest_story(
        url=f"https://outlet.example/{case.case_id.lower()}",
        title=case.title,
        summary=case.summary,
        outlet="Outlet",
        published_at=_FOUND_AT,
        found_at=_FOUND_AT,
    )
    if story is None:
        raise ValueError(f"{case.case_id}: the corpus story is no article")
    return story


def noul_cases(cases: Sequence[StoryCase] = STORY_CASES) -> list[NoulCase]:
    """The corpus as the production observation would send it, one story a request."""
    asked: list[NoulCase] = []
    for case in cases:
        stories = (_story(case),)
        [(key, question)] = repeat_questions(stories).items()
        state = repeat_state(stories, case.told)
        asked.append(
            NoulCase(case.case_id, case.split, case.lang, case.repeat, state, key, question)
        )
    return asked


if __name__ == "__main__":
    raise SystemExit(
        main_for(USAGE, "repeat", noul_cases(), ACCEPTANCE, description=__doc__.splitlines()[0])
    )
