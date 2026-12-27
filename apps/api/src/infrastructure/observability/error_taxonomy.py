"""The closed vocabulary of LLM API failures, and the one reader that assigns it.

One declaration, three consumers: the Prometheus label
``llm_api_errors_total{error_type=...}``, the ``token_usage_logs.failure_kind``
column (ADR-244) and the message a person is shown
(``domains/agents/api/error_messages``). A second reader would drift — two did,
until 2026-12-23: a spent balance was « unknown » to the metric and « quota » to
the person — and a new kind could silently exceed the column's ``String(32)``.

The vocabulary:

- ``rate_limit`` -- 429, the provider asks to slow down
- ``quota`` -- 402, or a 429 no wait will heal: the provider's credit is spent
- ``timeout`` -- no answer in time (408 included)
- ``invalid_request`` -- 400, 422 and every other refusal of the request itself
- ``context_length_exceeded`` -- the prompt exceeds the model's context window
- ``authentication`` -- 401, 403: a key absent, invalid or not allowed the model
- ``content_filter`` -- the provider's own filter refused the content
- ``model_not_found`` -- 404, or a model the provider retired (410)
- ``api_error`` -- 5xx, an error sent inside a stream, a connection lost or refused
- ``cancelled`` -- the call was cancelled before its answer ended, or the reader of its
  stream left: no failure of the provider, and nothing counts it as one (what it had
  reported of its usage is spend)
- ``unknown`` -- anything else

A failure is named from what it CARRIES, on the exception or on anything it wraps,
the most telling fact first: LangChain's type for a window that refused the prompt,
the provider's own code in the body of its refusal, the status of its answer,
LangChain's type for a failed model call (a refusal its structured output raises
has nothing else), a timeout, any other failure only the wire raises. Never from
the NAME of a class, which a library changes (langchain-openai 1.8 raises
``APITimeoutError`` as ``OpenAITimeoutError``), and from the words of a message
only when the failure carries nothing else, on a short list (ADR-220, ADR-303).

A transport's own failure (a cut socket, a refused connection) names the provider
only where the caller knows a model call raised it: the stream of a turn carries
the failures of everything a turn does, and a lost database connection is not the
provider's.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator, Mapping
from types import MappingProxyType
from typing import Final

import aiohttp
import anthropic
import httpx
import openai
from google.genai import errors as genai_errors
from langchain_core.exceptions import (
    ContextOverflowError,
    ModelAuthenticationError,
    ModelError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelTimeoutError,
)

from src.infrastructure.utils.request_outcome import answered_status, error_chain

#: The kind of a call that was cancelled: said as itself, never counted as a failure.
CANCELLED: Final = "cancelled"

#: The closed set. Shared by the metric label and the persisted column, so a
#: new kind is added here once and both follow.
LLM_FAILURE_KINDS: frozenset[str] = frozenset(
    {
        CANCELLED,
        "rate_limit",
        "quota",
        "timeout",
        "invalid_request",
        "context_length_exceeded",
        "authentication",
        "content_filter",
        "model_not_found",
        "api_error",
        "unknown",
    }
)

#: What a model provider's SDK raises, and what LangChain types as a failed model call
#: (``ModelError``, langchain-core 1.9): the provider's failure wherever it surfaces.
_PROVIDER_ERRORS: Final[tuple[type[BaseException], ...]] = (
    openai.APIError,
    anthropic.APIError,
    genai_errors.APIError,
    ModelError,
)
#: LangChain's own types, for a failure that carries nothing else: a refusal raised
#: by the structured output, or an error an adapter types with no SDK class behind it.
#: Read AFTER the provider's code and its status, which say more (a 400 its filter
#: decided is typed « invalid request »). A type no line names is still the provider's
#: failure: the wire's rung reads it.
_TYPED_KINDS: Final[tuple[tuple[type[BaseException], str], ...]] = (
    (ModelRefusalError, "content_filter"),
    (ModelTimeoutError, "timeout"),
    (ModelRateLimitError, "rate_limit"),
    (ModelAuthenticationError, "authentication"),
    (ModelPermissionDeniedError, "authentication"),
    (ModelNotFoundError, "model_not_found"),
    (ModelInvalidRequestError, "invalid_request"),
)
#: What a transport raises of its own: the provider's failure in a model call, anyone's
#: elsewhere.
_TRANSPORT_ERRORS: Final[tuple[type[BaseException], ...]] = (
    httpx.HTTPError,
    aiohttp.ClientError,
    ConnectionError,
)
#: Errors only the wire raises: a vendor SDK's or a transport's. In the chain of a
#: failed model call, one of them says the failure is the provider's, whether or not it
#: carries a status — an error event inside an OpenAI stream carries none, nor does a
#: cut inside aiohttp. Read by whoever decides to send a call again (``client_retries``).
WIRE_ERRORS: Final[tuple[type[BaseException], ...]] = _PROVIDER_ERRORS + _TRANSPORT_ERRORS

#: No answer came back in time: the language's own timeout (which ``asyncio.wait_for``
#: raises), the transport's, and the two SDK classes that carry no transport in their
#: chain when the SDK's own clock ended the wait.
_TIMEOUTS: Final[tuple[type[BaseException], ...]] = (
    TimeoutError,
    httpx.TimeoutException,
    openai.APITimeoutError,
    anthropic.APITimeoutError,
)

#: What a provider calls the failure in the body of its refusal, where its status says
#: less (a 400 its filter decided, a 429 no wait will heal) or nothing (an error sent
#: inside a stream that answered 200). Anthropic's error types (the SDK's own
#: ``ErrorObject`` literals), then the codes of the OpenAI wire and of DashScope's
#: content inspection, which LIA met in production messages before it read them here.
_PROVIDER_CODES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "overloaded_error": "api_error",
        "api_error": "api_error",
        "timeout_error": "timeout",
        "rate_limit_error": "rate_limit",
        "billing_error": "quota",
        "authentication_error": "authentication",
        "permission_error": "authentication",
        "not_found_error": "model_not_found",
        "server_error": "api_error",
        "rate_limit_exceeded": "rate_limit",
        "insufficient_quota": "quota",
        "invalid_api_key": "authentication",
        "model_not_found": "model_not_found",
        "context_length_exceeded": "context_length_exceeded",
        "content_policy_violation": "content_filter",
        "content_filter": "content_filter",
        "data_inspection_failed": "content_filter",
        "datainspectionfailed": "content_filter",
    }
)

#: The statuses that name a kind of their own; any other 4xx refuses the request
#: itself, any 5xx is the provider's failure.
_STATUS_KINDS: Final[Mapping[int, str]] = MappingProxyType(
    {
        401: "authentication",
        403: "authentication",
        402: "quota",
        404: "model_not_found",
        # 410 Gone is 404's permanent sibling: the tag EXISTED and the provider
        # retired it (measured 2026-09-10 on Ollama cloud).
        410: "model_not_found",
        408: "timeout",
        429: "rate_limit",
    }
)

#: The sentences still read when a failure carries no fact, the most specific
#: first. Kept short: every entry is a guess about someone else's wording.
_SENTENCES: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    (
        "context_length_exceeded",
        (
            "context_length_exceeded",
            "maximum context length",
            "context window",
            "too many tokens",
            "token limit",
        ),
    ),
    ("rate_limit", ("rate_limit", "resource_exhausted")),
    ("api_error", ("overloaded", "service_unavailable", "server_error", "capacity")),
    ("authentication", ("api key", "api_key", "authentication", "unauthorized", "credentials")),
    ("quota", ("insufficient balance", "insufficient_quota", "billing")),
    ("model_not_found", ("model_not_found",)),
    (
        "content_filter",
        (
            "datainspectionfailed",
            "content_policy_violation",
            "inappropriate content",
            "content_filter",
            "safety_block",
            "responsible_ai",
            "harm_category",
            "blocked by",
            "content management",
            "output data may contain",
        ),
    ),
    ("timeout", ("timeout",)),
)
#: A status quoted in a sentence counts ONLY in an HTTP-ish context (string start, or
#: after error/status/code/http): a bare substring turned « requested 4290 tokens »
#: and a Pydantic bound of 503 into « the service is saturated, retry » (ADR-220).
_STATUS_IN_A_SENTENCE: Final = re.compile(
    r"(?:^|\berror\b|\bstatus\b|\bcode\b|\bhttp\b)\W{0,3}(429|500|502|503|529)\b"
)


def _assert_tables_name_declared_kinds() -> None:
    """Refuse to import with a table naming a kind the vocabulary does not declare.

    Raises:
        RuntimeError: A code, a status or a sentence maps to an undeclared kind: it
            would ship a metric label and a ``failure_kind`` nothing reads.
    """
    named = {
        *_PROVIDER_CODES.values(),
        *_STATUS_KINDS.values(),
        *(kind for kind, _words in _SENTENCES),
    }
    undeclared = named - LLM_FAILURE_KINDS
    if undeclared:
        raise RuntimeError(f"Failure tables name undeclared kinds: {sorted(undeclared)}")


_assert_tables_name_declared_kinds()


def classify_llm_error(error: BaseException, *, from_a_model_call: bool = True) -> str:
    """Name a failure, from what it carries.

    Args:
        error: What was raised, possibly wrapped by LangChain or by a caller.
        from_a_model_call: Whether a model call is known to have raised it (a
            callback's ``on_llm_error``, a sub-loop's model). False where it may come
            from anything a turn does: a transport's own failure then names no kind.

    Returns:
        A member of ``LLM_FAILURE_KINDS``; ``unknown`` when the failure carries no
        fact and reads as none of the sentences still held.
    """
    if isinstance(error, asyncio.CancelledError | GeneratorExit):
        # The cancellation itself, never one behind a timeout: ``asyncio.timeout``
        # raises its ``TimeoutError`` FROM the cancellation it caused. A stream whose
        # reader left before its end is closed where it rests, and LangChain ends the
        # run on that ``GeneratorExit``: the same fact, from the reader's side.
        return CANCELLED
    chain = tuple(error_chain(error))
    if _holds(chain, (ContextOverflowError,)):
        return "context_length_exceeded"
    coded = next(_provider_kinds(chain), None)
    if coded is not None:
        return coded
    answered = next(_status_kinds(chain), None)
    if answered is not None:
        return answered
    typed = next((kind for types, kind in _TYPED_KINDS if _holds(chain, (types,))), None)
    if typed is not None:
        return typed
    if _holds(chain, _TIMEOUTS):
        return "timeout"
    if _holds(chain, _PROVIDER_ERRORS) or (from_a_model_call and _holds(chain, _TRANSPORT_ERRORS)):
        return "api_error"
    return _sentence_kind(str(error).lower())


def _holds(chain: tuple[BaseException, ...], types: tuple[type[BaseException], ...]) -> bool:
    """Whether the failure, or anything it wraps, is one of ``types``."""
    return any(isinstance(link, types) for link in chain)


def _provider_kinds(chain: tuple[BaseException, ...]) -> Iterator[str]:
    """The kinds the provider's own codes name, outermost first.

    The OpenAI SDK keeps the ``error`` object of the body and its ``code``; the
    Anthropic SDK keeps the whole body, its ``error`` naming a ``type``.
    """
    for link in chain:
        if not isinstance(link, openai.APIError | anthropic.APIError):
            continue
        inner = link.body.get("error") if isinstance(link.body, Mapping) else None
        described = inner if isinstance(inner, Mapping) else link.body
        named = [getattr(link, "code", None)]
        if isinstance(described, Mapping):
            named += [described.get("code"), described.get("type")]
        for word in named:
            kind = _PROVIDER_CODES.get(word.lower()) if isinstance(word, str) else None
            if kind is not None:
                yield kind


def _status_kinds(chain: tuple[BaseException, ...]) -> Iterator[str]:
    """The kinds the statuses along the failure name, outermost first."""
    for link in chain:
        kind = _status_kind(answered_status(link)[0])
        if kind is not None:
            yield kind


def _status_kind(status: int | None) -> str | None:
    """The kind an HTTP error status names; None for anything that is not one."""
    if status is None or not 400 <= status < 600:
        return None
    return _STATUS_KINDS.get(status, "api_error" if status >= 500 else "invalid_request")


def _sentence_kind(sentence: str) -> str:
    """The last resort: a bare sentence, when the failure carries nothing else.

    A status it quotes is read as a status; else the first list that holds one of
    its words names it.
    """
    quoted = _STATUS_IN_A_SENTENCE.search(sentence)
    if quoted is not None:
        return _status_kind(int(quoted.group(1))) or "unknown"
    for kind, words in _SENTENCES:
        if any(word in sentence for word in words):
            return kind
    return "unknown"
