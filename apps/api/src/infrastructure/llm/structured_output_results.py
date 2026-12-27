"""What every structured-output door does with an answer, in the one order that is safe.

Whatever carried it — a native JSON, a declared call, a prompted text, in one piece or shown
while the model wrote it (ADR-275 amendment 2026-12-22):

1. an answer its provider says to discard is refused, however whole it looks: declined
   (ADR-303), or out of the schema it was asked for (ADR-306);
2. a whole one is kept, even when the budget ended right after it;
3. a cut one is refused before any repair, which would close it into a shorter object;
4. a complete but misspelt one is repaired (``tool_call_rescue``), and the rest is a miss.

« Whole » is decided HERE, never taken from a library's parser. LangChain's are made to show an
answer while it is being written: they close what it left open, and until that day a half-written
« APPROVE, because it is le » read as an approval, always on Ollama and on any provider once
streamed. A JSON answer is validated as the text it arrived as; a call is what an adapter read
to the end of its text, in one piece (no door asks for a stream), and never one that Claude's
API may have closed itself (``output_truncation.may_close_a_cut_call``). Only what a vendor's
SDK reads to its end (OpenAI's strict mode) is taken as read.
"""

from __future__ import annotations

import json
from typing import Any, Final

import structlog
from langchain_core.messages import AIMessage
from pydantic import BaseModel, ValidationError

from src.core.constants import STRUCTURED_OUTPUT_DIAGNOSTIC_MAX_CHARS
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.output_refusal import (
    discarded_reason,
    failed_parse_refusal,
    provider_refusal,
)
from src.infrastructure.llm.output_truncation import (
    is_failed_parse_interrupted,
    is_failed_parse_truncated,
    is_output_truncated,
    is_schema_unmatched,
    may_close_a_cut_call,
    raise_truncated,
)
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputDeclinedError,
    StructuredOutputError,
)
from src.infrastructure.llm.tool_call_rescue import (
    invalid_call_arguments,
    refusal_verdict,
    repair_refused_answer,
)
from src.infrastructure.observability.metrics_errors import llm_structured_output_outcomes_total
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = structlog.get_logger(__name__)

#: A schema the provider refused in its strict form, then accepted in a tolerant one.
FORM_RESCUED: Final[str] = "form_rescued"
#: A schema the provider refused in every form.
FORM_REFUSED: Final[str] = "form_refused"


def count_outcome(provider: str, schema_name: str, outcome: str) -> None:
    """Count each settled response once, distinguishing repair from exact output.

    The first response a provider settles for a schema also exports that pair's
    form series at zero: no list names every provider and schema in use, and a
    later rescue or refusal then reads as a rise to StructuredOutputFormRefused
    (ADR-119). Only a pair whose very first response is refused stays unseen.
    """
    export_at_zero(
        llm_structured_output_outcomes_total,
        provider=(provider,),
        schema=(schema_name,),
        outcome=(FORM_RESCUED, FORM_REFUSED),
    )
    llm_structured_output_outcomes_total.labels(
        provider=provider, schema=schema_name, outcome=outcome
    ).inc()


def refuse_if_stopped_in_call(error: BaseException, provider: str, schema_name: str) -> None:
    """Say as itself a model call that failed on an answer its provider cut or declined.

    The SDK may parse the answer inside the call (OpenAI's strict schema): its failure
    on a stopped answer then reaches the door before any message, and would otherwise read
    as the model's validation defect — which the retry wrapper resends.

    Args:
        error: What the model call raised.
        provider: Provider name (logging, metrics, error payload).
        schema_name: Target schema name.

    Raises:
        StructuredOutputTruncatedError: The provider reported the answer cut at its budget.
        StructuredOutputDeclinedError: The provider declined it.
        StructuredOutputError: The provider says the answer never ended, for a reason of
            its own: the same request may be asked again.
    """
    if failed_parse_refusal(error) is not None:
        raise rejected_output(None, error, provider, schema_name) from error
    if is_failed_parse_truncated(error):
        count_outcome(provider, schema_name, "truncated")
        raise_truncated(None, provider, schema_name)
    if is_failed_parse_interrupted(error):
        count_outcome(provider, schema_name, "truncated")
        raise_truncated(None, provider, schema_name, interrupted=True)


def rejected_output(
    raw: Any,
    parsing_error: BaseException | None,
    provider: str,
    schema_name: str,
) -> StructuredOutputError:
    """Name the observed refusal, count it and retain its private diagnostic payload.

    Raw values travel on the exception only; logs carry a content-free verdict.
    """
    # A provider's explicit refusal is not a successful extraction.
    refused = (provider_refusal(raw) or failed_parse_refusal(parsing_error)) is not None
    if refused:
        reason = "provider declared refusal"
    elif is_schema_unmatched(raw):
        reason = "provider could not match the schema"
    else:
        reason = refusal_verdict(raw, parsing_error)
    logger.warning(
        "structured_output_tool_call_rejected",
        provider=provider,
        schema=schema_name,
        reason=reason,
    )
    count_outcome(provider, schema_name, "rejected")
    text = _text_of(raw)
    failure, met = (
        (StructuredOutputDeclinedError, "refused")
        if refused
        else (StructuredOutputError, "returned no parsable payload")
    )
    return failure(
        f"Structured output {met} for {schema_name} ({reason})",
        provider=provider,
        schema_name=schema_name,
        raw_output=(text or invalid_call_arguments(raw))[:STRUCTURED_OUTPUT_DIAGNOSTIC_MAX_CHARS]
        or None,
        original_error=parsing_error if isinstance(parsing_error, Exception) else None,
    )


def settle_answer[T: BaseModel](
    raw: Any, whole: T | None, schema: type[T], provider: str
) -> T | None:
    """The answer a door hands over, counted once, in the one safe order (module docstring).

    Args:
        raw: The message the model returned, whose metadata carry the provider's verdict.
        whole: That message read to its end by the class (:func:`read_json`,
            :func:`read_call`), or None when it did not read.
        schema: The schema the door was given, without relaxed constraints.
        provider: Provider id for error classification and outcome metrics.

    Returns:
        ``whole``, else the repaired answer. None on a miss, which is not counted: the door
        refuses it (:func:`rejected_output`) or hands the request to the next one.

    Raises:
        StructuredOutputTruncatedError: The provider cut the answer and none came whole.
        StructuredOutputDeclinedError: The provider declined to answer.
        StructuredOutputError: The provider could not match the schema, or was interrupted.
    """
    name = schema.__name__
    if discarded_reason(raw) is not None:
        raise rejected_output(raw, None, provider, name)
    if whole is not None:
        count_outcome(provider, name, "parsed")
        return whole
    if is_output_truncated(raw):
        count_outcome(provider, name, "truncated")
        raise_truncated(raw, provider, name)
    repaired, outcome = repair_refused_answer(raw, schema, provider, name)
    if repaired is not None:
        count_outcome(provider, name, outcome)
    return repaired


def settle_native_result[T: BaseModel](
    bundle: object, schema: type[T], provider: str, *, json_output: bool
) -> T:
    """Settle what a provider's native request returned; a miss is final.

    Args:
        bundle: LangChain's include_raw result, or an already parsed model.
        schema: The original output schema, without relaxed constraints.
        provider: Provider id for error classification and outcome metrics.
        json_output: The answer is JSON text, which nobody read to its end
            (``NativeForm.answered_in_text``).

    Returns:
        A validated result; an explicitly empty result is still a result.

    Raises:
        StructuredOutputError: The response is refused, incomplete or cannot be validated.
    """
    raw = bundle.get("raw") if isinstance(bundle, dict) else None
    whole, error = _read_bundle(bundle, schema, json_output=json_output)
    answer = settle_answer(raw, whole, schema, provider)
    if answer is None:
        raise rejected_output(raw, error, provider, schema.__name__)
    return answer


def _read_bundle[T: BaseModel](
    bundle: object, schema: type[T], *, json_output: bool
) -> tuple[T | None, Exception | None]:
    """The answer of a native request: the message first, a library's reading of it last."""
    if not isinstance(bundle, dict):
        return (bundle if isinstance(bundle, schema) else None), None
    raw, parsed = bundle.get("raw"), bundle.get("parsed")
    if json_output and raw is not None:
        return read_json(raw, schema)
    if isinstance(raw, AIMessage) and (raw.tool_calls or raw.invalid_tool_calls):
        return read_call(raw, schema)
    if isinstance(parsed, dict):
        return read_declared(parsed, schema)
    return (parsed if isinstance(parsed, schema) else None), bundle.get("parsing_error")


def read_call[T: BaseModel](
    message: Any, schema: type[T]
) -> tuple[T | None, ValidationError | None]:
    """The call a message holds, read by the class the door was given.

    Args:
        message: The ``AIMessage`` the model returned, its calls read to the end of their text.
        schema: The schema the door was given.

    Returns:
        The validated instance, or the validation error that refused it; neither when there is
        no call, or when the provider may have closed it itself.
    """
    calls = message.tool_calls if isinstance(message, AIMessage) else []
    if not calls or may_close_a_cut_call(message):
        return None, None
    # The one asked for, should the model have called something else before it.
    call = next((call for call in calls if call["name"] == schema.__name__), calls[0])
    return read_declared(call["args"], schema)


def read_json[T: BaseModel](message: Any, schema: type[T]) -> tuple[T | None, Exception | None]:
    """An answer written as JSON text, read to its end as an adapter reads a call's arguments.

    Args:
        message: The ``AIMessage`` the model returned.
        schema: The schema the door was given.

    Returns:
        The validated instance, or the error that refused the text: no bracket is added.
    """
    try:
        answer = json.loads(_text_of(message), strict=False)
    except (json.JSONDecodeError, RecursionError) as exc:
        return None, exc
    return read_declared(answer, schema)


def read_declared[T: BaseModel](
    arguments: Any, schema: type[T]
) -> tuple[T | None, ValidationError | None]:
    """What the model wrote for a schema, read by the class the door was given.

    Args:
        arguments: The arguments of a call, or the value of a JSON text.
        schema: The schema the door was given.

    Returns:
        The validated instance, or the validation error that refused it.
    """
    try:
        return schema.model_validate(arguments), None
    except ValidationError as exc:
        return None, exc


def _text_of(message: Any) -> str:
    return coerce_content_to_text(getattr(message, "content", None) or "")
