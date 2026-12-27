"""What the person is told of a failed turn follows the ONE reader of failures (ADR-220, ex-F6).

``_classify_error`` guessed on ``str(exception)`` substrings: any message
containing "429"/"500"/"502"/"503"/"529" became "transient" — a context-length
error citing "4290 tokens" told the user "the service is saturated, retry"
(retrying can never fix it), and a Pydantic bound of 503 did the same. The
three most frequent OPERATIONS failures (bad key → 401, model not allowed →
403, model name typo → 404) all fell into "unknown" and produced the least
useful message, while the SDK exposed ``status_code`` on the exception the
whole time.

Since 2026-12-23 the category is DERIVED from the kind the shared reader names
(``infrastructure/observability/error_taxonomy``): the metric and the message can no
longer disagree. The stream of a turn carries the failures of everything the turn
does, so a transport's own failure, which nothing ties to a provider, keeps the
generic message. The historical false positives are pinned as regression cases.
"""

from __future__ import annotations

from collections.abc import Callable

import anthropic
import httpx
import openai
import pytest
from langchain_core.exceptions import ContextOverflowError

from src.domains.agents.api import error_messages
from src.domains.agents.api.error_messages import SSEErrorMessages
from src.infrastructure.llm.structured_output_errors import provider_status
from src.infrastructure.observability.error_taxonomy import LLM_FAILURE_KINDS

LANGS = ("fr", "en", "es", "de", "it", "zh-CN")

_REQUEST = httpx.Request("POST", "https://provider.test/v1/chat")


class _WithStatus(Exception):
    """Provider-SDK-shaped exception: ``status_code`` on the exception."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


def _refused(status: int, **body: str) -> openai.APIStatusError:
    """An OpenAI-wire refusal, the ``error`` object of its body kept by the SDK."""
    return openai.APIStatusError(
        "refused", response=httpx.Response(status, request=_REQUEST), body=body or None
    )


class TestStatusCodeFirst:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (401, "auth"),
            (403, "auth"),
            (402, "quota"),
            (404, "not_found"),
            (410, "not_found"),
            (408, "timeout"),
            (429, "transient"),
            (500, "transient"),
            (502, "transient"),
            (503, "transient"),
            (529, "transient"),
            (400, "unknown"),
            (422, "unknown"),
        ],
    )
    def test_status_code_decides(self, status: int, expected: str) -> None:
        assert SSEErrorMessages._classify_error(_WithStatus("x", status)) == expected

    def test_the_status_of_an_httpx_response_decides(self) -> None:
        refused = httpx.HTTPStatusError(
            "refused", request=_REQUEST, response=httpx.Response(401, request=_REQUEST)
        )
        assert SSEErrorMessages._classify_error(refused) == "auth"

    def test_retired_model_is_not_transient(self) -> None:
        """A tag the provider RETIRED must never advise a retry.

        Measured 2026-09-10 against Ollama cloud: of eight tags, two answered
        200, two 402 and four 410 — `<tag> was retired at <date>`, the dates
        spread from 2026-06-16 to 2026-07-31. The ladder did not name 410, so
        it fell to "unknown", whose generic text ends on « veuillez réessayer »
        about a model that will never answer again. 410 is 404's permanent
        sibling — the tag is gone upstream — so it takes the same category,
        whose message already points at the screen where the name is changed.
        """
        exc = _WithStatus("deepseek-v3.2 was retired at 2026-07-15", 410)

        assert SSEErrorMessages._classify_error(exc) == "not_found"
        assert SSEErrorMessages.stream_error(exc, language="fr") == (
            SSEErrorMessages._model_not_found_error("fr")
        )

    def test_real_ollama_response_error_exposes_its_status(self) -> None:
        """The REAL exception, not a stand-in that already answers the question.

        `_WithStatus` proves the ladder; it cannot prove that the object the
        provider actually raises carries a status the reader can read. The
        installed `ollama.ResponseError` takes `(error, status_code)` and keeps
        it on `status_code` — pinned here so an SDK upgrade that renames the
        attribute fails a test instead of silently sending every retired tag
        back to « please try again ». Verified end to end in the dev container
        on 2026-09-10 against the live server (`ResponseError`, status 410).
        """
        from ollama import ResponseError

        exc = ResponseError("deepseek-v3.2 was retired at 2026-07-15", 410)

        assert provider_status(exc) == 410
        assert SSEErrorMessages._classify_error(exc) == "not_found"

    def test_status_beats_misleading_text(self) -> None:
        """A 401 whose message mentions a timeout is still an auth failure."""
        exc = _WithStatus("connection timeout while validating api key", 401)
        assert SSEErrorMessages._classify_error(exc) == "auth"


class TestTheProvidersOwnCode:
    """The body of a refusal says what its status cannot."""

    def test_a_429_no_wait_will_heal_is_a_spent_credit(self) -> None:
        assert SSEErrorMessages._classify_error(_refused(429, code="insufficient_quota")) == "quota"

    def test_a_400_its_filter_decided_is_told_as_a_filter(self) -> None:
        refused = _refused(400, code="content_policy_violation")
        assert SSEErrorMessages._classify_error(refused) == "content_filter"


class TestHistoricalFalsePositives:
    """The audit's measured misclassifications — all must stop being transient."""

    @pytest.mark.parametrize(
        ("message", "expected"),
        [
            (
                "maximum context length is 4096 tokens, however you requested 4290 tokens",
                # Named for what it is since the one reader: the window refused the prompt.
                "context_overflow",
            ),
            ("max_tokens must be <= 5000 for this model", "unknown"),
            ("Input should be less than or equal to 503", "unknown"),
        ],
    )
    def test_token_and_validation_messages_are_not_transient(
        self, message: str, expected: str
    ) -> None:
        assert SSEErrorMessages._classify_error(ValueError(message)) == expected

    def test_google_style_leading_code_stays_transient(self) -> None:
        """google-api-core prefixes the numeric code — that context is real."""
        exc = Exception("429 Quota exceeded for quota metric 'Generate requests'")
        assert SSEErrorMessages._classify_error(exc) == "transient"

    def test_error_code_context_stays_transient(self) -> None:
        assert SSEErrorMessages._classify_error(Exception("Error code: 529")) == "transient"


class TestWhatAnSdkRaisesWithoutAStatus:
    """The SDK's own classes, never their names: a library renames them."""

    @pytest.mark.parametrize(
        ("build", "expected"),
        [
            (lambda: openai.APIConnectionError(request=_REQUEST), "transient"),
            (lambda: anthropic.APIConnectionError(request=_REQUEST), "transient"),
            (lambda: openai.APITimeoutError(_REQUEST), "timeout"),
            (lambda: anthropic.APITimeoutError(_REQUEST), "timeout"),
        ],
        ids=["openai lost", "claude lost", "openai timeout", "claude timeout"],
    )
    def test_the_class_decides_without_status(
        self, build: Callable[[], Exception], expected: str
    ) -> None:
        assert SSEErrorMessages._classify_error(build()) == expected

    def test_a_stranger_named_like_an_sdk_error_is_a_stranger(self) -> None:
        stranger = type("RateLimitError", (Exception,), {})("boom")
        assert SSEErrorMessages._classify_error(stranger) == "unknown"


class TestAFailureNothingTiesToAProvider:
    """A turn's stream carries more than model calls: no provider is blamed on a guess."""

    @pytest.mark.parametrize(
        "build",
        [
            lambda: httpx.RemoteProtocolError("peer closed", request=_REQUEST),
            lambda: httpx.ConnectError("refused", request=_REQUEST),
            ConnectionResetError,
        ],
        ids=["cut stream", "refused connection", "reset socket"],
    )
    def test_a_transport_failure_keeps_the_generic_message(
        self, build: Callable[[], Exception]
    ) -> None:
        assert SSEErrorMessages._classify_error(build()) == "unknown"

    @pytest.mark.parametrize(
        "build",
        [TimeoutError, lambda: httpx.ReadTimeout("silent", request=_REQUEST)],
        ids=["wall clock", "read timeout"],
    )
    def test_a_wait_that_ended_is_told_as_one(self, build: Callable[[], Exception]) -> None:
        """« It took too long » blames nobody, and is truer than « a problem occurred »."""
        assert SSEErrorMessages._classify_error(build()) == "timeout"


class TestLastResortKeywords:
    @pytest.mark.parametrize(
        ("message", "expected"),
        [
            ("Incorrect API key provided: sk-***", "auth"),
            ("invalid_api_key", "auth"),
            ("Insufficient Balance", "quota"),
            ("insufficient_quota: check your plan and billing details", "quota"),
            ("model_not_found: the model `gpt-x` does not exist", "not_found"),
            ("overloaded, try again", "transient"),
            ("request timeout", "timeout"),
        ],
    )
    def test_keywords(self, message: str, expected: str) -> None:
        assert SSEErrorMessages._classify_error(Exception(message)) == expected


class TestEveryKindIsTold:
    def test_every_kind_of_failure_has_its_category(self) -> None:
        assert error_messages._CATEGORY_OF_KIND.keys() == LLM_FAILURE_KINDS

    def test_a_kind_without_a_category_stops_the_import(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(error_messages, "_CATEGORY_OF_KIND", {"timeout": "timeout"})
        with pytest.raises(RuntimeError, match="quota"):
            error_messages._assert_every_kind_is_told()


class TestMessagesForNewCategories:
    """Every dispatcher names the failure instead of the vaguest message."""

    @pytest.mark.parametrize("lang", LANGS)
    def test_six_languages_and_distinct_from_generic(self, lang: str) -> None:
        auth = SSEErrorMessages.stream_error(_WithStatus("x", 401), language=lang)
        not_found = SSEErrorMessages.stream_error(_WithStatus("x", 404), language=lang)
        quota = SSEErrorMessages.stream_error(_WithStatus("x", 402), language=lang)
        generic = SSEErrorMessages.stream_error(ValueError("boom"), language=lang)

        assert len({auth, not_found, quota, generic}) == 4  # four distinct texts

    def test_the_stream_error_routes_the_new_categories(self) -> None:
        """The stream error names a credentials failure instead of the generic text."""
        auth = SSEErrorMessages.stream_error(_WithStatus("x", 401), language="en")
        generic = SSEErrorMessages.stream_error(ValueError("boom"), language="en")

        assert auth != generic
        assert "key" in auth or "credentials" in auth or "configuration" in auth


class _RefusedForLength(_WithStatus, ContextOverflowError):
    """Provider-shaped overflow: the SDK's 400 AND LangChain's overflow type."""


class TestAWindowThatRefusedTheTurn:
    """Lot 15: « try again » fails again; the person is told what helps."""

    @pytest.mark.parametrize("lang", LANGS)
    @pytest.mark.parametrize(
        "refusal",
        [ContextOverflowError("too long"), _RefusedForLength("too long", 400)],
        ids=["langchain", "provider-400"],
    )
    def test_the_overflow_is_named_with_the_command_that_helps(
        self, lang: str, refusal: Exception
    ) -> None:
        said = SSEErrorMessages.stream_error(refusal, language=lang)

        assert "/resume" in said
        assert said != SSEErrorMessages.stream_error(ValueError("boom"), language=lang)
