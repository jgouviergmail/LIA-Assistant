"""Coded private refusals, translated by the native client."""

from typing import Literal, NoReturn

import structlog
from pydantic import BaseModel, ValidationError

from src.core.constants import TRAINING_INVALID_ANSWER_LOGGED_ERRORS_MAX
from src.core.exceptions import raise_private_refusal

logger = structlog.get_logger(__name__)

TrainingFailure = Literal[
    "training_quota_refused",
    "training_pricing_unavailable",
    "training_context_limit",
    "training_incomplete_answer",
    "training_invalid_answer",
    "language_partner_wrong_language",
    "training_provider_failure",
    "training_authority_refused",
    "training_configuration_unavailable",
    "training_feedback_unsupported",
    "training_research_unavailable",
]

#: The key of an ``extra_forbidden`` error is one the model invented: words, never a field.
_UNDECLARED: Literal["<undeclared>"] = "<undeclared>"


class InvocationRefused(ValueError):
    """A bounded machine-readable reason; no provider or person's wording."""

    def __init__(self, code: TrainingFailure) -> None:
        self.code = code
        super().__init__(code)


def refuse(code: str, status: int = 409) -> NoReturn:
    """Raise a native API refusal without logging personal words."""
    raise_private_refusal(code, status, log_event="training_request_refused")


def _field(location: tuple[int | str, ...], error_type: str) -> str:
    """A declared field's path; the key an undeclared field carries is never logged."""
    parts = [str(part) for part in location]
    if error_type == "extra_forbidden" and parts:
        parts[-1] = _UNDECLARED
    return ".".join(parts)


def invalid_answer(
    error: ValidationError, *, call_kind: str, answer_model: type[BaseModel]
) -> InvocationRefused:
    """Say which fields a paid answer broke, never their words, and refuse it.

    A paid answer outside its contract is never sent again, so its log is the only trace of
    why it was refused: five situation cards were refused on 24 Nov 2026 for an overlong
    partner brief that nothing named.

    Args:
        error: The validation of the answer against the model its call expects.
        call_kind: The call that produced the answer (``prepare``, ``actor``…).
        answer_model: The model the answer was validated against.

    Returns:
        The ``training_invalid_answer`` refusal, for the caller to raise.
    """
    problems = error.errors(include_url=False, include_context=False, include_input=False)
    shown = problems[:TRAINING_INVALID_ANSWER_LOGGED_ERRORS_MAX]
    logger.warning(
        "training_answer_invalid",
        call_kind=call_kind,
        answer_model=answer_model.__name__,
        fields=[_field(problem["loc"], problem["type"]) for problem in shown],
        error_types=[problem["type"] for problem in shown],
        error_count=error.error_count(),
    )
    return InvocationRefused("training_invalid_answer")
