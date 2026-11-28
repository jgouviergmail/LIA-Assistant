"""The language bounds the workspace publishes are the ones its write doors enforce (ADR-184).

Each bound is read from the published schema, then proven on the model that enforces it: a
value exactly at the bound is accepted, one character more is refused. A bound published but
enforced elsewhere, or enforced but never published, fails here.
"""

from collections.abc import Callable

import pytest
from pydantic import BaseModel, ValidationError

from src.domains.training.language_schemas import DrillGiven, HelpRequest, ImmersionProfile
from src.domains.training.workspace_schemas import TrainingBounds

pytestmark = pytest.mark.unit


def _published(name: str) -> int:
    """The bound the workspace hands the browser, as its schema declares it."""
    default = TrainingBounds.model_fields[name].default
    assert isinstance(default, int), f"{name} publishes no default"
    return default


def _drill_focus(text: str) -> BaseModel:
    return ImmersionProfile(
        language="it",
        variant="it-IT",
        level="B1",
        explanation="en",
        activity="drill",
        focus=text,
    )


def _answer(text: str) -> BaseModel:
    return DrillGiven(index=0, text=text)


def _question(text: str) -> BaseModel:
    return HelpRequest(kind="ask", question=text)


@pytest.mark.parametrize(
    ("bound", "build"),
    [
        ("language_focus_chars", _drill_focus),
        ("language_answer_chars", _answer),
        ("help_question_chars", _question),
    ],
)
def test_a_published_bound_is_the_enforced_one(
    bound: str, build: Callable[[str], BaseModel]
) -> None:
    limit = _published(bound)

    build("a" * limit)
    with pytest.raises(ValidationError):
        build("a" * (limit + 1))
