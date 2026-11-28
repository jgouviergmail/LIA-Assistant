"""Coded refusals of the learning store, translated by the browser."""

from typing import Literal, NoReturn

from src.core.exceptions import raise_private_refusal

LearningFailure = Literal[
    "language_learner_unavailable",
    "language_learner_revision_conflict",
    "language_variant_mismatch",
    "language_entry_unavailable",
    "language_entry_exists",
    "language_entry_revision_conflict",
    "language_notebook_full",
    "language_review_conflict",
]


def refuse(code: LearningFailure, status: int = 409) -> NoReturn:
    """Raise a private refusal that names its code and none of the person's words."""
    raise_private_refusal(code, status, log_event="language_learning_refused")
