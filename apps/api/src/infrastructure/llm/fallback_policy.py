"""Fail over to another model only when the primary's outcome is known (owner decision Q3 (a)).

``ModelFallbackMiddleware`` called the next model of its chain on ANY failure of the
primary. After a timeout, or a connection lost once the request was sent, the primary's
generation may still be running and billed: calling another model then buys the same
generation a second time, on another provider — the relaunch the owner ruled out on
2026-10-28 (ADR-221 amendment). A failure whose outcome is known still fails over,
which is what the operator's chain (``FALLBACK_MODELS``, ADR-244) is for: the provider
answered with an error status, or the request never reached it.

NOT MOUNTED: no model call enters the chain today. The agent middleware stack that
could mount it never did and left on 2026-12-22 (ADR-107 amendment (d)); the policy
and the function that builds the chain stay here until the owner decides where the
calls that run should enter it (ADR-221, still open).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import ModelFallbackMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse

from src.core.config import settings
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.utils.request_outcome import outcome_unknown

logger = get_logger(__name__)


class _OutcomeUnknown(BaseException):
    """Carries an unknown-outcome failure past the fallback loop, which catches ``Exception``."""

    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error


class KnownOutcomeFallbackMiddleware(ModelFallbackMiddleware):
    """The fallback chain, entered only for a failure whose outcome is known."""

    def wrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], ModelResponse[Any]],
    ) -> ModelResponse[Any]:
        def guarded(attempt: ModelRequest[Any]) -> ModelResponse[Any]:
            try:
                return handler(attempt)
            except Exception as error:
                if outcome_unknown(error):
                    raise _OutcomeUnknown(error) from error
                raise

        try:
            return super().wrap_model_call(request, guarded)
        except _OutcomeUnknown as stop:
            raise stop.error from stop.error.__cause__

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        async def guarded(attempt: ModelRequest[Any]) -> ModelResponse[Any]:
            try:
                return await handler(attempt)
            except Exception as error:
                if outcome_unknown(error):
                    raise _OutcomeUnknown(error) from error
                raise

        try:
            return await super().awrap_model_call(request, guarded)
        except _OutcomeUnknown as stop:
            raise stop.error from stop.error.__cause__


def create_fallback_middleware(primary_model: str) -> KnownOutcomeFallbackMiddleware | None:
    """Build the failover chain for a loop whose own model is ``primary_model``.

    The chain holds the fallbacks the catalogue can serve (ADR-244), in the configured
    order, and never the primary again: its client already spent its relaunch budget
    (one layer of retries, Q3 of 2026-10-28). It is entered only on a failure whose
    outcome is known (``KnownOutcomeFallbackMiddleware``).

    Args:
        primary_model: The model the loop calls first.

    Returns:
        The middleware, or None when no fallback is reachable or the library's
        signature does not match.
    """
    try:
        # Only the entries the catalogue can actually serve (ADR-244). Mounting
        # a chain whose targets do not exist is worse than mounting none: the
        # middleware reports a failover capability the deployment does not have.
        from src.infrastructure.llm.failover import usable_fallback_models

        fallback_models = [
            name
            for name in usable_fallback_models(settings.fallback_models)
            if name != primary_model
        ]

        if not fallback_models:
            logger.warning(
                "fallback_middleware_no_fallbacks",
                primary_model=primary_model,
                configured=settings.fallback_models,
                msg="No reachable fallback model - middleware disabled",
            )
            return None

        middleware = KnownOutcomeFallbackMiddleware(*fallback_models)

        logger.info(
            "fallback_middleware_created",
            primary_model=primary_model,
            fallback_models=fallback_models,
            total_models=1 + len(fallback_models),
        )

        return middleware

    except TypeError as e:
        # API mismatch - log and disable
        logger.warning(
            "fallback_middleware_api_mismatch",
            error_type=type(e).__name__,
            msg="ModelFallbackMiddleware API doesn't match expected signature",
        )
        return None
    except (ImportError, ValueError, RuntimeError, AttributeError) as e:
        logger.error(
            "middleware_creation_failed",
            middleware="ModelFallbackMiddleware",
            error_type=type(e).__name__,
        )
        return None


__all__ = ["KnownOutcomeFallbackMiddleware", "create_fallback_middleware"]
