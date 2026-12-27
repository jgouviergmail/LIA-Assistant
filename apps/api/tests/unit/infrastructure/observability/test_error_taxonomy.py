"""One reader names a failed model call, from what the failure carries and never from its name.

Two classifiers used to answer « what went wrong » on one exception: the metric label read
the NAME of its class and words of its message, the person's message read its status. They
disagreed (a spent balance was « unknown » to one and « quota » to the other), and a library
that renames a class (``APITimeoutError`` raised as ``OpenAITimeoutError``) turned every
timeout into « unknown ».

These tests hold the reader to the objects the SDKs really raise — a class of the SDK, the
status of the answer, the provider's own code in its body, the transport's failure — on the
exception itself or on what it wraps, and to the short list of bare sentences it still reads
when a failure carries nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import aiohttp
import anthropic
import httpx
import ollama
import openai
import pytest
from google.genai import errors as genai_errors
from langchain_core.exceptions import (
    ContextOverflowError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelTimeoutError,
)
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError
from langchain_openai.chat_models.base import (
    OpenAIInvalidRequestError,
    OpenAIRefusalError,
    OpenAIResponsesServerError,
)

from src.infrastructure.llm.structured_output_errors import StructuredOutputCallError
from src.infrastructure.observability.error_taxonomy import LLM_FAILURE_KINDS, classify_llm_error

pytestmark = pytest.mark.unit

_REQUEST = httpx.Request("POST", "https://provider.test/v1/chat")


def _answered(status: int) -> httpx.Response:
    return httpx.Response(status, request=_REQUEST)


def _openai(cls: type[openai.APIStatusError], status: int, **body: Any) -> openai.APIStatusError:
    """An OpenAI-wire refusal: the SDK keeps the ``error`` object of the body."""
    return cls("refused", response=_answered(status), body=body or None)


def _claude(
    cls: type[anthropic.APIStatusError], status: int, kind: str
) -> anthropic.APIStatusError:
    """A Claude refusal: the SDK keeps the whole body, its ``error`` naming the type."""
    body = {"type": "error", "error": {"type": kind, "message": "refused"}}
    return cls("refused", response=_answered(status), body=body)


def _caused[E: BaseException](error: E, cause: BaseException) -> E:
    """``error`` as it is raised ``from cause``."""
    error.__cause__ = cause
    return error


def _wrapped(cause: BaseException) -> StructuredOutputCallError:
    """What a door of LIA raises around a provider's failure."""
    return _caused(StructuredOutputCallError("door failed", "p", "S"), cause)


def _while_handling(first: BaseException) -> RuntimeError:
    """An error raised while another was being handled, with no ``from``."""
    try:
        try:
            raise first
        except type(first):
            raise RuntimeError("could not finish the call")  # noqa: B904 - the case under test
    except RuntimeError as error:
        return error


def _with_code(code: int) -> Exception:
    error = Exception("closed")
    error.code = code  # type: ignore[attr-defined]
    return error


_STRUCTURAL: list[tuple[str, Callable[[], BaseException], str]] = [
    # The status of the answer, on the classes each SDK raises.
    ("openai 429", lambda: _openai(openai.RateLimitError, 429), "rate_limit"),
    ("openai 401", lambda: _openai(openai.AuthenticationError, 401), "authentication"),
    ("openai 403", lambda: _openai(openai.PermissionDeniedError, 403), "authentication"),
    ("openai 404", lambda: _openai(openai.NotFoundError, 404), "model_not_found"),
    ("openai 400", lambda: _openai(openai.BadRequestError, 400), "invalid_request"),
    ("openai 422", lambda: _openai(openai.UnprocessableEntityError, 422), "invalid_request"),
    ("openai 500", lambda: _openai(openai.InternalServerError, 500), "api_error"),
    ("a spent balance", lambda: _openai(openai.APIStatusError, 402), "quota"),
    (
        "a retired tag",
        lambda: ollama.ResponseError("retired at 2026-07-15", 410),
        "model_not_found",
    ),
    ("a request timeout said by status", lambda: _openai(openai.APIStatusError, 408), "timeout"),
    (
        "claude 429",
        lambda: _claude(anthropic.RateLimitError, 429, "rate_limit_error"),
        "rate_limit",
    ),
    (
        "claude 529",
        lambda: _claude(anthropic.OverloadedError, 529, "overloaded_error"),
        "api_error",
    ),
    (
        "gemini 429",
        lambda: genai_errors.ClientError(429, {"error": {"status": "RESOURCE_EXHAUSTED"}}),
        "rate_limit",
    ),
    (
        "gemini 503",
        lambda: genai_errors.ServerError(503, {"error": {"status": "UNAVAILABLE"}}),
        "api_error",
    ),
    (
        "a status on the response of an httpx error",
        lambda: httpx.HTTPStatusError("refused", request=_REQUEST, response=_answered(401)),
        "authentication",
    ),
    # No answer at all: the SDK's own classes, the transport's, the language's.
    ("openai timeout", lambda: openai.APITimeoutError(_REQUEST), "timeout"),
    ("openai lost", lambda: openai.APIConnectionError(request=_REQUEST), "api_error"),
    ("claude timeout", lambda: anthropic.APITimeoutError(_REQUEST), "timeout"),
    ("claude lost", lambda: anthropic.APIConnectionError(request=_REQUEST), "api_error"),
    ("a read timeout", lambda: httpx.ReadTimeout("silent", request=_REQUEST), "timeout"),
    ("a refused connection", lambda: httpx.ConnectError("refused", request=_REQUEST), "api_error"),
    (
        "a cut stream",
        lambda: httpx.RemoteProtocolError("peer closed", request=_REQUEST),
        "api_error",
    ),
    ("an aiohttp failure", lambda: aiohttp.ClientConnectionError("lost"), "api_error"),
    ("a wall clock", TimeoutError, "timeout"),
    ("a reset socket", ConnectionResetError, "api_error"),
    # The provider's own code says more than its status.
    (
        "a 429 that no wait will heal",
        lambda: _openai(openai.RateLimitError, 429, code="insufficient_quota"),
        "quota",
    ),
    (
        "a 400 its filter decided",
        lambda: _openai(openai.BadRequestError, 400, code="content_policy_violation"),
        "content_filter",
    ),
    (
        "a 400 DashScope's inspection decided",
        lambda: _openai(openai.BadRequestError, 400, code="data_inspection_failed"),
        "content_filter",
    ),
    (
        "a 400 for a prompt too long",
        lambda: _openai(openai.BadRequestError, 400, code="context_length_exceeded"),
        "context_length_exceeded",
    ),
    ("claude billing", lambda: _claude(anthropic.APIStatusError, 402, "billing_error"), "quota"),
    # An error event inside a stream that answered 200: only the body says it.
    (
        "claude overloaded mid-stream",
        lambda: _claude(anthropic.APIStatusError, 200, "overloaded_error"),
        "api_error",
    ),
    (
        "openai error event mid-stream",
        lambda: openai.APIError("stream failed", _REQUEST, body={"type": "server_error"}),
        "api_error",
    ),
    # LangChain's own type for a window that refused the prompt, whatever it also is.
    ("an overflow", lambda: ContextOverflowError("too long"), "context_length_exceeded"),
    # What wraps the failure never hides it.
    ("behind a door of LIA", lambda: _wrapped(_openai(openai.RateLimitError, 429)), "rate_limit"),
    (
        "behind LangChain's Gemini error",
        lambda: _caused(
            ChatGoogleGenerativeAIError("call failed"),
            genai_errors.ClientError(403, {"error": {"status": "PERMISSION_DENIED"}}),
        ),
        "authentication",
    ),
    (
        "raised while a timeout was handled",
        lambda: _while_handling(httpx.ReadTimeout("silent", request=_REQUEST)),
        "timeout",
    ),
    (
        "raised while a refused key was handled",
        lambda: _while_handling(_openai(openai.AuthenticationError, 401)),
        "authentication",
    ),
]


@pytest.mark.parametrize(
    ("build", "kind"),
    [(build, kind) for _name, build, kind in _STRUCTURAL],
    ids=[name for name, _build, _kind in _STRUCTURAL],
)
def test_a_failure_is_named_by_what_it_carries(
    build: Callable[[], BaseException], kind: str
) -> None:
    assert classify_llm_error(build()) == kind


@pytest.mark.parametrize(
    ("build", "kind"),
    [
        (lambda: httpx.ConnectError("refused", request=_REQUEST), "unknown"),
        (lambda: httpx.RemoteProtocolError("peer closed", request=_REQUEST), "unknown"),
        (lambda: aiohttp.ClientConnectionError("lost"), "unknown"),
        (lambda: _caused(RuntimeError("query failed"), ConnectionResetError()), "unknown"),
        # What an SDK or a status says is the provider's wherever it surfaces.
        (lambda: openai.APIConnectionError(request=_REQUEST), "api_error"),
        (lambda: _openai(openai.InternalServerError, 500), "api_error"),
        (lambda: _claude(anthropic.APIStatusError, 200, "overloaded_error"), "api_error"),
        # « It took too long » blames nobody.
        (TimeoutError, "timeout"),
        (lambda: httpx.ReadTimeout("silent", request=_REQUEST), "timeout"),
    ],
    ids=[
        "refused connection",
        "cut stream",
        "aiohttp",
        "a lost database socket",
        "sdk connection error",
        "sdk 500",
        "error event mid-stream",
        "wall clock",
        "read timeout",
    ],
)
def test_outside_a_model_call_a_transport_failure_names_no_provider(
    build: Callable[[], BaseException], kind: str
) -> None:
    """The stream of a turn carries the failures of everything the turn does."""
    assert classify_llm_error(build(), from_a_model_call=False) == kind


class _NamedByNoTable(ModelError):
    """A failure of a model call LangChain may type tomorrow."""


@pytest.mark.parametrize(
    ("build", "kind"),
    [
        (ModelRefusalError, "content_filter"),
        (
            lambda: OpenAIRefusalError("Model output was stopped by a content filter"),
            "content_filter",
        ),
        (lambda: ModelTimeoutError("no answer"), "timeout"),
        (lambda: ModelRateLimitError("slow down"), "rate_limit"),
        (lambda: ModelAuthenticationError("no key"), "authentication"),
        (lambda: ModelPermissionDeniedError("not this model"), "authentication"),
        (lambda: ModelNotFoundError("no such model"), "model_not_found"),
        (lambda: ModelInvalidRequestError("bad request"), "invalid_request"),
        (lambda: ModelAPIError("outage"), "api_error"),
        (lambda: ModelConnectionError("unreachable"), "api_error"),
        # A failed Responses stream: a ValueError, with no SDK class behind it.
        (lambda: OpenAIResponsesServerError("server_error"), "api_error"),
        (lambda: _NamedByNoTable("something new"), "api_error"),
        (lambda: _wrapped(ModelRefusalError()), "content_filter"),
    ],
    ids=[
        "refusal",
        "openai refusal on a filter",
        "timeout",
        "rate limit",
        "authentication",
        "permission",
        "not found",
        "invalid request",
        "server failure",
        "unreachable",
        "failed responses stream",
        "a type no table names",
        "a refusal behind a door of LIA",
    ],
)
@pytest.mark.parametrize("from_a_model_call", [True, False])
def test_langchain_s_own_type_names_a_failure_that_carries_nothing_else(
    build: Callable[[], BaseException], kind: str, from_a_model_call: bool
) -> None:
    """Typed by the adapter (langchain-core 1.9): a model's failure wherever it surfaces."""
    assert classify_llm_error(build(), from_a_model_call=from_a_model_call) == kind


def test_the_provider_s_code_says_more_than_the_type_langchain_gave_it() -> None:
    """A 400 its filter decided is typed « invalid request » by the adapter."""
    typed = OpenAIInvalidRequestError(
        "refused",
        response=_answered(400),
        body={"code": "content_policy_violation"},
    )
    assert classify_llm_error(typed) == "content_filter"


def test_the_name_of_a_class_decides_nothing() -> None:
    """A library renames its classes: a stranger called like an SDK error is a stranger."""
    stranger = type("APITimeoutError", (Exception,), {})("boom")
    assert classify_llm_error(stranger) == "unknown"


def test_a_subclass_under_another_name_is_still_what_it_is() -> None:
    """What the uplift changed: the SDK's timeout, raised under LangChain's own name."""
    renamed = type("OpenAITimeoutError", (openai.APITimeoutError,), {})
    assert classify_llm_error(renamed(_REQUEST)) == "timeout"


def test_the_status_of_the_answer_outweighs_its_words() -> None:
    refused = openai.AuthenticationError(
        "connection timeout while validating api key, error 503",
        response=_answered(401),
        body=None,
    )
    assert classify_llm_error(refused) == "authentication"


@pytest.mark.parametrize("code", [0, 200, 302, 1006, 4290])
def test_a_number_that_is_no_error_status_is_no_fact(code: int) -> None:
    """A websocket's close code or a count carried as ``code`` is not an HTTP refusal."""
    assert classify_llm_error(_with_code(code)) == "unknown"


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("maximum context length exceeded", "context_length_exceeded"),
        ("rate_limit exceeded", "rate_limit"),
        ("429 Quota exceeded for quota metric 'Generate requests'", "rate_limit"),
        ("Error code: 529", "api_error"),
        ("overloaded, try again", "api_error"),
        ("Incorrect API key provided: sk-***", "authentication"),
        ("invalid_api_key", "authentication"),
        ("Insufficient Balance", "quota"),
        ("insufficient_quota: check your plan and billing details", "quota"),
        ("model_not_found: the model `gpt-x` does not exist", "model_not_found"),
        ("DataInspectionFailed: output data may contain inappropriate content", "content_filter"),
        ("request timeout", "timeout"),
    ],
)
def test_a_bare_sentence_is_read_when_nothing_else_is_known(sentence: str, kind: str) -> None:
    assert classify_llm_error(ValueError(sentence)) == kind


@pytest.mark.parametrize(
    "sentence",
    [
        "max_tokens must be <= 5000 for this model",
        "Input should be less than or equal to 503",
        "you requested 4290 tokens",
        "some random error",
        "",
    ],
)
def test_a_number_inside_a_sentence_is_not_a_status(sentence: str) -> None:
    """Measured (ADR-220): « 4290 tokens » read as a 429, a bound of 503 as an outage."""
    assert classify_llm_error(ValueError(sentence)) == "unknown"


def test_every_verdict_is_a_declared_kind() -> None:
    verdicts = {classify_llm_error(build()) for _name, build, _kind in _STRUCTURAL}
    assert verdicts <= LLM_FAILURE_KINDS
    assert {"quota", "unknown"} <= LLM_FAILURE_KINDS
