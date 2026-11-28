"""Settle a structured response identically after buffering or reasoning streaming.

The SDK's JSON parser accepts incomplete JSON. Native JSON therefore respects
explicit refusals and validates the original text before the truncation verdict
and mechanical repairs, while tool parsers retain their already validated result
(ADR-275, ADR-306).
"""

from __future__ import annotations

from typing import Final

import structlog
from langchain_core.messages import BaseMessage
from pydantic import BaseModel, ValidationError

from src.core.constants import STRUCTURED_OUTPUT_DIAGNOSTIC_MAX_CHARS
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.output_refusal import provider_refusal
from src.infrastructure.llm.output_truncation import (
    is_failed_parse_truncated,
    is_output_truncated,
    raise_truncated,
)
from src.infrastructure.llm.structured_output_errors import StructuredOutputError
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


def refuse_if_cut_in_call(error: BaseException, provider: str, schema_name: str) -> None:
    """A model call that failed on an answer the provider cut is a truncation (ADR-275).

    The SDK may parse the answer inside the call (OpenAI's strict schema): its failure
    on a cut answer then reaches the door before any message, and would otherwise read
    as the model's validation defect — which the retry wrapper resends.

    Args:
        error: What the model call raised.
        provider: Provider name (logging, metrics, error payload).
        schema_name: Target schema name.

    Raises:
        StructuredOutputTruncatedError: The provider reported the answer cut at its budget.
    """
    if is_failed_parse_truncated(error):
        count_outcome(provider, schema_name, "truncated")
        raise_truncated(None, provider, schema_name)


def rejected_output(
    raw: BaseMessage | None,
    parsing_error: BaseException | None,
    provider: str,
    schema_name: str,
) -> StructuredOutputError:
    """Name the observed refusal and retain its private diagnostic payload.

    Raw values travel on the exception only; logs carry a content-free verdict.
    """
    # A provider's explicit refusal is not a successful extraction.
    refused = provider_refusal(raw) is not None
    reason = "provider declared refusal" if refused else refusal_verdict(raw, parsing_error)
    logger.warning(
        "structured_output_tool_call_rejected",
        provider=provider,
        schema=schema_name,
        reason=reason,
    )
    count_outcome(provider, schema_name, "rejected")
    text = coerce_content_to_text(raw.content if raw is not None else "")
    message = (
        f"Structured output refused for {schema_name} ({reason})"
        if refused
        else f"Structured output returned no parsable payload for {schema_name} ({reason})"
    )
    return StructuredOutputError(
        message,
        provider=provider,
        schema_name=schema_name,
        raw_output=(text or invalid_call_arguments(raw))[:STRUCTURED_OUTPUT_DIAGNOSTIC_MAX_CHARS]
        or None,
        original_error=parsing_error if isinstance(parsing_error, Exception) else None,
    )


def settle_native_result[T: BaseModel](
    bundle: object, schema: type[T], provider: str, *, json_output: bool
) -> T:
    """Validate, refuse a cut, then repair a complete answer without another call.

    Args:
        bundle: LangChain's include_raw result, or an already parsed model.
        schema: The original output schema, without relaxed constraints.
        provider: Provider id for error classification and outcome metrics.
        json_output: Validate unmodified JSON instead of trusting SDK repairs.

    Returns:
        A validated result; an explicitly empty result is still a result.

    Raises:
        StructuredOutputError: The response is refused, incomplete or cannot be validated.
    """
    parsed = bundle.get("parsed") if isinstance(bundle, dict) else bundle
    raw = bundle.get("raw") if isinstance(bundle, dict) else None
    error = bundle.get("parsing_error") if isinstance(bundle, dict) else None
    if json_output:
        if provider_refusal(raw) is not None:
            raise rejected_output(raw, error, provider, schema.__name__)
        parsed, error = _parse_complete_json(raw, schema)
    elif isinstance(parsed, dict):
        # A declared function's arguments (``request_form``): read by the class.
        parsed, error = read_declared(parsed, schema)
    if isinstance(parsed, schema):
        count_outcome(provider, schema.__name__, "parsed")
        return parsed
    if is_output_truncated(raw):
        count_outcome(provider, schema.__name__, "truncated")
        raise_truncated(raw, provider, schema.__name__)
    repaired, outcome = repair_refused_answer(raw, schema, provider, schema.__name__)
    if repaired is not None:
        count_outcome(provider, schema.__name__, outcome)
        return repaired
    raise rejected_output(raw, error, provider, schema.__name__)


def read_streamed(result: object, schema: type[BaseModel]) -> object:
    """A streamed structured result, read by the class when it is a declared function's arguments.

    Args:
        result: What the parsed-only stream returned.
        schema: The schema the door was given.

    Returns:
        A validated instance for arguments, ``result`` itself otherwise.

    Raises:
        ValidationError: The arguments do not validate.
    """
    return schema.model_validate(result) if isinstance(result, dict) else result


def read_declared[T: BaseModel](
    arguments: dict[str, object], schema: type[T]
) -> tuple[T | None, ValidationError | None]:
    """A declared function's arguments, read by the class the door was given.

    Args:
        arguments: What the provider's parser returned for a schema sent as a dict.
        schema: The schema the door was given.

    Returns:
        The validated instance, or the validation error that refused it.
    """
    try:
        return schema.model_validate(arguments), None
    except ValidationError as exc:
        return None, exc


def _parse_complete_json[T: BaseModel](
    raw: BaseMessage | None, schema: type[T]
) -> tuple[T | None, ValidationError | None]:
    """No bracket completion: a validated result must have arrived whole."""
    try:
        return (
            schema.model_validate_json(
                coerce_content_to_text(raw.content if raw is not None else "")
            ),
            None,
        )
    except ValidationError as exc:
        return None, exc
