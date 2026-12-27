"""What a structured-output call raises (ADR-220, ADR-275).

Extracted from ``structured_output.py`` (file-size ratchet), the way
``strict_schema`` was: the error taxonomy is self-contained, and every caller
keeps importing it from ``structured_output``, which re-exports it.

The classes share one hierarchy: callers of ``StructuredOutputError`` keep
handling every failure, while a retry owner can distinguish an unusable answer
from a truncated or a declined one, a deterministic provider refusal or a call that
failed before any answer came back (``client_retries.may_be_asked_again``).
"""

from __future__ import annotations

from src.infrastructure.utils.request_outcome import answered_status


class StructuredOutputError(Exception):
    """Raised when structured output generation or parsing fails."""

    def __init__(
        self,
        message: str,
        provider: str,
        schema_name: str,
        raw_output: str | None = None,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.schema_name = schema_name
        self.raw_output = raw_output
        self.original_error = original_error


class StructuredOutputTruncatedError(StructuredOutputError):
    """The provider stopped at its output budget, or with the context window full (ADR-275).

    The payload is incomplete by the provider's own account, and the same
    prompt cannot complete it — so nothing retries this one, and no rescue may
    close it into a shorter, valid-looking object.
    """


class StructuredOutputDeclinedError(StructuredOutputError):
    """The provider declined to answer: nothing it wrote may be used (ADR-303).

    An HTTP success that holds no answer. « Sending the same request to the same model
    usually returns another refusal » (Claude's documentation, 2026-12-22), so nothing
    sends it again unchanged. An answer the provider could not match to the schema is
    not one of them: it may match the next time (ADR-306).
    """


class StructuredOutputRefusedError(StructuredOutputError):
    """The provider refused a request that cannot succeed unchanged.

    ``constrained`` says whether the refused request was a form the provider compiles into a
    grammar (``structured_output_forms``): another form of it may then be answered.
    """

    def __init__(
        self,
        *,
        status_code: int,
        provider: str,
        schema_name: str,
        original_error: Exception,
        constrained: bool = False,
    ) -> None:
        super().__init__(
            f"{provider} refused structured output with HTTP {status_code}",
            provider=provider,
            schema_name=schema_name,
            original_error=original_error,
        )
        self.status_code = status_code
        self.constrained = constrained


class StructuredOutputCallError(StructuredOutputError):
    """The model call itself raised: no answer came back to read.

    A provider's error status, a transport failure or a timeout, never an answer
    the door could not use. The provider's exception is both the ``__cause__`` and
    the ``original_error``, where whoever decides on a retry reads what the provider
    wrote (ADR-303): the discussion backoff defers on a 429 or a ``Retry-After``,
    and the retry wrapper leaves a client that owns its retries to them
    (``client_retries.caller_may_relaunch``). Until 2026-10-23 the auto-tool door
    turned this failure into « produced no valid tool call » with no cause: a
    discussion's context pass was
    lost to an Anthropic 503 that way, counted as the model's rejection.
    """


def _provider_status(error: BaseException) -> tuple[int | None, str | None]:
    """The HTTP status and retry hint the provider attached to the failure, if any.

    Walks ``__cause__`` because langchain re-raises a provider failure wrapped
    (``ChatGoogleGenerativeAIError`` around google-genai's ``ClientError``, whose
    status is its ``code``): the outermost status found decides, as in
    ``embedding_retry_reason``. What ONE exception says of its status is read by
    ``request_outcome.answered_status``, shared with the reader of a failure's kind.
    """
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        status, hint = answered_status(current)
        if status is not None:
            return status, hint
        current = current.__cause__
    return None, None


def provider_answered(error: BaseException) -> bool:
    """Whether the provider attached an HTTP status to the failure (it answered)."""
    return _provider_status(error)[0] is not None


def provider_status(error: BaseException) -> int | None:
    """Return the provider's structural HTTP status through native SDK wrappers."""
    return _provider_status(error)[0]


def provider_refused(error: BaseException) -> bool:
    """Whether the failure is a deterministic refusal no resend of the request can heal.

    SDKs expose a status and response, so no provider message is parsed; the
    status is read through the wrappers langchain adds (``_provider_status``).
    Honor the provider's explicit retry hint, and retain timeout, conflict,
    early-data and rate-limit responses as retryable rather than treating every
    4xx alike.
    """
    status, hint = _provider_status(error)
    if status is None or hint == "true":
        return False
    return hint == "false" or (400 <= status < 500 and status not in {408, 409, 425, 429})


def raise_if_provider_refused(
    error: Exception, provider: str, schema_name: str, *, constrained: bool = False
) -> None:
    """Preserve deterministic HTTP failures before a fallback can erase them."""
    if not provider_refused(error):
        return
    raise StructuredOutputRefusedError(
        status_code=_provider_status(error)[0] or 0,
        provider=provider,
        schema_name=schema_name,
        original_error=error,
        constrained=constrained,
    ) from error


def call_failure(
    error: Exception, provider: str, schema_name: str, door: str, *, constrained: bool = False
) -> StructuredOutputCallError:
    """The error a door raises when its model call raised ``error``.

    A deterministic refusal is raised as itself first: resending the unchanged
    request cannot heal it, which a failed call may.

    Args:
        error: What the model call raised.
        provider: The provider name.
        schema_name: The schema the call was asked for.
        door: The door's name, the subject of the message.
        constrained: The request was a form the provider compiles into a grammar.

    Returns:
        The failed-call error, for the door to raise ``from error``.

    Raises:
        StructuredOutputRefusedError: ``error`` is a deterministic provider refusal.
    """
    raise_if_provider_refused(error, provider, schema_name, constrained=constrained)
    return StructuredOutputCallError(
        f"{door} failed: {error}", provider=provider, schema_name=schema_name, original_error=error
    )
