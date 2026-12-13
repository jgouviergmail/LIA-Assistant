"""Base API exception: its logging and Prometheus metrics, recorded where it is answered.

Internal module (``_`` prefix): holds ``BaseAPIException`` so that both the
central taxonomy (``src.core.exceptions``) and the domain-specific families
(``src.core.exceptions_domains``) can subclass it without a circular import.
Consumers keep importing everything from ``src.core.exceptions`` (façade).

ADR Reference: ADR-002 (Unified Error Handling), ADR-124 (rule #18 phase 2).
"""

from typing import Any

from fastapi import HTTPException

from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class BaseAPIException(HTTPException):
    """
    Base exception class for all API exceptions.

    Provides structured logging, i18n support, and Prometheus metrics, recorded
    where the refusal is ANSWERED (``record_answer``, ADR-023 amendment
    2026-12-13): constructing one records a DEBUG trace and nothing else. A
    refusal a caller catches to decide something — a probe, a fallback, a source
    read as stale — is no answer: it used to log at its level and count an HTTP
    error at every construction, from any of the 349 sites that catch one (a
    daily ``authorization_failed`` from a consent probe, measured 2026-12-13).
    """

    def __init__(
        self,
        status_code: int,
        detail: str | dict[str, Any],
        log_level: str = "warning",
        log_event: str | None = None,
        headers: dict[str, str] | None = None,
        **log_context: Any,
    ) -> None:
        """
        Initialize API exception; what it says is recorded when it is answered.

        Args:
            status_code: HTTP status code
            detail: Error message (user-facing), or a structured dict for
                typed contracts the client must distinguish (e.g. the 410
                tombstone or the step-up 403)
            log_level: Logging level its answer is recorded at (debug, info,
                warning, error, critical)
            log_event: Structured log event name (defaults to detail)
            headers: Optional HTTP response headers (e.g. Retry-After,
                X-Requires-Reconnect) forwarded to the FastAPI response
            **log_context: Additional context for structured logging
        """
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        default_event = (
            detail.lower().replace(" ", "_")
            if isinstance(detail, str)
            else str(detail.get("error", "structured_api_error"))
        )
        self.log_level = log_level
        self.log_event = log_event or default_event
        self.log_context = log_context
        #: The event as declared, ``None`` when none was: what the metric categories read.
        self._declared_event = log_event
        self._answered = False
        # A trace for whoever debugs a probe; the answer is what operators read.
        logger.debug(self.log_event, raised_status=status_code, **log_context)

    def record_answer(self, endpoint: str | None = None) -> None:
        """Log at the declared level and count, once, where the refusal is answered.

        Called by the door that turns it into an answer: the API's exception
        handler for an HTTP request, the socket that closes on it for a socket.

        Args:
            endpoint: The route template that answered; the context's ``endpoint``,
                else ``unknown``, when no route did.
        """
        if self._answered:
            return
        self._answered = True
        log_method = getattr(logger, self.log_level, logger.warning)
        log_method(self.log_event, **self.log_context)

        # METRICS: Track HTTP errors by status code and exception type
        from src.infrastructure.observability.metrics_errors import (
            http_client_errors_total,
            http_errors_total,
            http_server_errors_total,
        )

        http_errors_total.labels(
            status_code=str(self.status_code),
            exception_type=self.__class__.__name__,
            endpoint=endpoint or self.log_context.get("endpoint", "unknown"),
        ).inc()
        if 400 <= self.status_code < 500:
            error_type = self._classify_client_error(self.status_code, self._declared_event)
            http_client_errors_total.labels(error_type=error_type).inc()
        elif 500 <= self.status_code < 600:
            error_type = self._classify_server_error(self.status_code, self._declared_event)
            http_server_errors_total.labels(error_type=error_type).inc()

    @staticmethod
    def _classify_client_error(status_code: int, log_event: str | None) -> str:
        """
        Classify 4xx client errors into standard categories for metrics.

        Error taxonomy:
        - authentication_failed: 401 Unauthorized
        - authorization_failed: 403 Forbidden
        - resource_not_found: 404 Not Found
        - resource_conflict: 409 Conflict
        - validation_failed: 400 Bad Request, 422 Unprocessable Entity
        - rate_limit_exceeded: 429 Too Many Requests
        """
        if status_code == 401:
            return "authentication_failed"
        elif status_code == 403:
            return "authorization_failed"
        elif status_code == 404:
            return "resource_not_found"
        elif status_code == 409:
            return "resource_conflict"
        elif status_code == 429:
            return "rate_limit_exceeded"
        elif status_code in (400, 422):
            return "validation_failed"
        else:
            return "client_error_other"

    @staticmethod
    def _classify_server_error(status_code: int, log_event: str | None) -> str:
        """
        Classify 5xx server errors into standard categories for metrics.

        Error taxonomy:
        - external_service_error: 503 Service Unavailable (OAuth, API calls)
        - database_error: 500 with database context
        - llm_service_error: 500 with LLM context
        - timeout_error: 504 Gateway Timeout
        - internal_server_error: 500 other
        """
        if status_code == 503:
            # Check log_event for service type
            if log_event and "service_error" in log_event:
                return "external_service_error"
            return "service_unavailable"
        elif status_code == 504:
            return "timeout_error"
        elif status_code == 500:
            # Infer from log_event
            if log_event:
                if "database" in log_event or "db" in log_event:
                    return "database_error"
                elif "llm" in log_event or "openai" in log_event or "anthropic" in log_event:
                    return "llm_service_error"
            return "internal_server_error"
        else:
            return "server_error_other"
