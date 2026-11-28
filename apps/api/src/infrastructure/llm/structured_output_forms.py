"""A request form the provider refuses is sent once in the form that compiles no grammar.

A provider compiles some request forms into a grammar — Claude's native JSON, OpenAI's strict
schema, Ollama's ``format`` — and refuses one past limits it only partly publishes (« Schema is
too complex for compilation », measured on 2026-11-24 with a schema its explicit limits
admitted). A permissive validator refuses a shape too (Gemini's function declarations). The refusal says nothing of the model: the same request in a form
with no grammar may well be answered. So a refusal of the request's SHAPE (HTTP 400 or 422, before
any byte) is answered by the provider's tolerant form, once:

- its native door with no grammar where it has one — Claude's tool, OpenAI's non-strict function
  — when the refused form was the constrained one;
- otherwise the prompt-engineered JSON, which sends no schema to any decoder.

A native door that cannot carry a schema at all is not asked first: Gemini's function calling and
a union of objects go to the prompt-engineered JSON from the start (``native_form``).

The tolerant answer is kept only if it validates (the outcome classifies the refusal, never its
words: CLAUDE.md « classify retryability structurally »), counted on
``llm_structured_output_outcomes_total`` (``form_rescued`` | ``form_refused``) and alerted
(``StructuredOutputFormRefused``): the cure is at the schema's source, the
``OutputSchema`` base. What was accepted is remembered per (provider, model, schema) in the
process, so the next call does not pay the refused round trip again. A refusal no other shape can
heal (401, 403, 404, 413...) and a refusal after the first streamed byte are said as themselves.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Final, Generic, Literal, TypeVar

import structlog
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from pydantic import BaseModel

from src.infrastructure.llm.client_retries import may_send_in_another_form
from src.infrastructure.llm.native_form import native_door_carries
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputError,
    StructuredOutputRefusedError,
)
from src.infrastructure.llm.structured_output_results import (
    FORM_REFUSED,
    FORM_RESCUED,
    count_outcome,
)

logger = structlog.get_logger(__name__)

T = TypeVar("T")
M = TypeVar("M", bound=BaseModel)

#: The statuses a refused SHAPE answers with: the request as sent was invalid.
FORM_REFUSAL_STATUSES: Final = frozenset({400, 422})
#: The providers whose native door has a form compiling no grammar beside the one that does.
UNCONSTRAINED_NATIVE: Final = frozenset({"anthropic", "openai"})

TolerantForm = Literal["unconstrained", "json"]

#: The form each (provider, model, schema) was last answered in after a refusal, per process.
_tolerated: dict[tuple[str, str, str], TolerantForm] = {}


def reset_tolerated_forms() -> None:
    """Forget what was learned (test isolation)."""
    _tolerated.clear()


def _heals(refused: StructuredOutputRefusedError, llm: object) -> bool:
    """Whether another shape of the same request may succeed where this one was refused."""
    cause = refused.original_error or refused
    return refused.status_code in FORM_REFUSAL_STATUSES and may_send_in_another_form(llm, cause)


def _tolerant_form(provider: str, refused: StructuredOutputRefusedError) -> TolerantForm:
    if refused.constrained and provider in UNCONSTRAINED_NATIVE:
        return "unconstrained"
    return "json"


async def through_tolerant_form(
    *,
    native: Callable[[bool], Awaitable[T]],
    json_mode: Callable[[], Awaitable[T]],
    llm: object,
    provider: str,
    model: str,
    schema_name: str,
) -> T:
    """The native door's answer, or the tolerant form's when the native shape was refused.

    Args:
        native: Sends the request through the provider's native door; its argument says
            whether a grammar-constrained form is allowed.
        json_mode: Sends the request as prompt-engineered JSON.
        llm: The chat model, for the « another form » rule (``may_send_in_another_form``).
        provider: The provider id.
        model: The model id (the memory's key, with the provider and the schema).
        schema_name: The schema's class name.

    Returns:
        The validated answer.

    Raises:
        StructuredOutputRefusedError: The refusal no other shape healed — the first one when
            the tolerant form failed too.
        StructuredOutputError: Any other failure of the door, as the door raised it.
    """
    key = (provider, model, schema_name)
    learned = _tolerated.get(key)
    if learned is not None:
        return await (native(False) if learned == "unconstrained" else json_mode())
    try:
        return await native(True)
    except StructuredOutputRefusedError as refused:
        if not _heals(refused, llm):
            raise
        form = _tolerant_form(provider, refused)
        try:
            answer = await (native(False) if form == "unconstrained" else json_mode())
        except StructuredOutputError:
            count_outcome(provider, schema_name, FORM_REFUSED)
            logger.warning(
                "structured_output_form_refused",
                provider=provider,
                model=model,
                schema=schema_name,
                status=refused.status_code,
                tolerant_form=form,
            )
            raise refused from refused.__cause__
        _tolerated[key] = form
        count_outcome(provider, schema_name, FORM_RESCUED)
        logger.warning(
            "structured_output_form_rescued",
            provider=provider,
            model=model,
            schema=schema_name,
            status=refused.status_code,
            tolerant_form=form,
        )
        return answer


@dataclass(frozen=True, slots=True)
class DoorRequest(Generic[M]):
    """One structured request, as both doors of ``structured_output`` take it."""

    llm: BaseChatModel
    messages: list[BaseMessage]
    schema: type[M]
    provider: str
    reasoning_emit: Callable[[str], None] | None
    invoke_kwargs: dict[str, Any]


async def native_or_tolerant(
    native_door: Callable[..., Awaitable[M]],
    json_door: Callable[..., Awaitable[M]],
    request: DoorRequest[M],
    *,
    model: str,
) -> M:
    """The native door's answer, a refused request shape sent once in the tolerant form.

    A schema the provider's native door cannot carry at all (``native_door_carries``) is asked
    as prompt-engineered JSON from the start: nothing was refused, so nothing is counted.

    Args:
        native_door: ``structured_output._get_native_structured_output``.
        json_door: ``structured_output._get_json_mode_fallback``.
        request: The request both doors are given.
        model: The model id.

    Returns:
        The validated answer (see :func:`through_tolerant_form`).
    """
    common: dict[str, Any] = {
        "llm": request.llm,
        "messages": request.messages,
        "schema": request.schema,
        "provider": request.provider,
        "reasoning_emit": request.reasoning_emit,
        **request.invoke_kwargs,
    }
    if not native_door_carries(request.provider, request.schema):
        return await json_door(**common)
    return await through_tolerant_form(
        native=lambda allow_constrained: native_door(**common, allow_constrained=allow_constrained),
        json_mode=lambda: json_door(**common),
        llm=request.llm,
        provider=request.provider,
        model=model,
        schema_name=request.schema.__name__,
    )


__all__ = [
    "FORM_REFUSAL_STATUSES",
    "UNCONSTRAINED_NATIVE",
    "DoorRequest",
    "TolerantForm",
    "native_or_tolerant",
    "reset_tolerated_forms",
    "through_tolerant_form",
]
