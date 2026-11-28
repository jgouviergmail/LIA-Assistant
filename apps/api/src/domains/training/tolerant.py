"""A part of a paid answer outside its bound leaves the answer; the answer stays.

A model answer is read once and never asked again. Where one optional part of it, or one item of
a list, breaks the bound its schema publishes, that part is removed and logged by its field and
error types, never its words; a list longer than its bound keeps its first items. A required
prose field a little past its bound keeps its whole sentences within it (``prose_within``); any
other required field outside its bound still refuses the answer (``errors.invalid_answer``).
The published JSON schema is unchanged, so what a validator removes, its producer could read.
"""

import re
from typing import Any, Final

import structlog
from pydantic import TypeAdapter, ValidationError, ValidatorFunctionWrapHandler, WrapValidator

from src.core.constants import TRAINING_PROSE_MIN_KEPT_FRACTION, TRAINING_PROSE_OVERFLOW_FRACTION

logger = structlog.get_logger(__name__)

#: Where a sentence ends: Latin marks with the quotes or brackets closing them, then a space or
#: the end of the text (so neither "3.14" nor a quote opening the next sentence ends one), or
#: full-width marks with their closing quotes.
_SENTENCE_END: Final = re.compile(r"[.!?…]+(?:\s?[»”’“\"')\]])*(?=\s|$)|[。！？]+[”’」』）]*")

#: The error types of one dropped part, by validation error, without its input.
_ERROR_DETAIL: Final = {"include_url": False, "include_context": False, "include_input": False}


def _said(answer_field: str, invalid: list[ValidationError], cut: int) -> None:
    """Log what left an answer: its field, how many parts, why; never a word of it."""
    if not invalid and not cut:
        return
    logger.info(
        "training_answer_parts_dropped",
        answer_field=answer_field,
        invalid_count=len(invalid),
        error_types=sorted(
            {problem["type"] for error in invalid for problem in error.errors(**_ERROR_DETAIL)}
        ),
        cut_count=cut,
    )


def items_within(item: Any, answer_field: str, limit: int) -> WrapValidator:
    """Keep a list's items that hold their bound, at most ``limit`` of them, in order.

    Args:
        item: The type of one item (a model, or an annotated ``str``).
        answer_field: The field's name, for the log.
        limit: The list's published ``max_length``.

    Returns:
        The validator to annotate the list with, beside its ``Field``.
    """
    adapter: TypeAdapter[Any] = TypeAdapter(item)

    def validate(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
        if not isinstance(value, list):
            return handler(value)
        kept: list[Any] = []
        invalid: list[ValidationError] = []
        for raw in value:
            try:
                # The validated item is kept: a model instance is not validated again, so a
                # part dropped inside it is dropped, and said, once.
                kept.append(adapter.validate_python(raw))
            except ValidationError as error:
                invalid.append(error)
        cut = max(len(kept) - limit, 0)
        _said(answer_field, invalid, cut)
        return handler(kept[:limit])

    return WrapValidator(validate)


def _cut_at_sentence(text: str, limit: int) -> str | None:
    """The text up to its last whole sentence within ``limit``, or None without a clean cut."""
    if len(text) > limit * (1 + TRAINING_PROSE_OVERFLOW_FRACTION):
        return None
    # The whole text is read, so a stop the bound splits from what follows it is seen for what
    # it is: the "3." of "3.14" ends no sentence.
    ends = [match.end() for match in _SENTENCE_END.finditer(text) if match.end() <= limit]
    if not ends or ends[-1] < limit * TRAINING_PROSE_MIN_KEPT_FRACTION:
        return None
    return text[: ends[-1]]


def prose_within(answer_field: str, limit: int) -> WrapValidator:
    """A required prose field a little past its bound is cut at its last whole sentence.

    Owner decision (25 November 2026): a paid answer whose required text runs at most
    ``TRAINING_PROSE_OVERFLOW_FRACTION`` past its bound keeps the text up to its last whole
    sentence within the bound, said in the log by its lengths; beyond that, or with no clean
    cut, the field's own ``max_length`` refuses the answer, as before.

    Args:
        answer_field: The field's name, for the log.
        limit: The field's published ``max_length``.

    Returns:
        The validator to annotate the field with, beside its ``Field``.
    """

    def validate(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
        if not isinstance(value, str) or len(value) <= limit:
            return handler(value)
        # A prose field holds its words, never their margins: what fits once stripped is whole.
        text = value.strip()
        if len(text) <= limit:
            return handler(text)
        kept = _cut_at_sentence(text, limit)
        if kept is None:
            return handler(value)
        logger.info(
            "training_answer_parts_cut",
            answer_field=answer_field,
            written_chars=len(text),
            kept_chars=len(kept),
        )
        return handler(kept)

    return WrapValidator(validate)


def optional_part(answer_field: str, absent: Any) -> WrapValidator:
    """An optional part that breaks its bound reads as absent.

    Args:
        answer_field: The field's name, for the log.
        absent: What the field holds when the part is dropped (``None``, ``""``).

    Returns:
        The validator to annotate the field with, beside its ``Field``.
    """

    def validate(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
        try:
            return handler(value)
        except ValidationError as error:
            _said(answer_field, [error], 0)
            return absent

    return WrapValidator(validate)
