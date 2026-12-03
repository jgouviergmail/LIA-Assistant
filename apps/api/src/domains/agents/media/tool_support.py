"""What the Media tools share: the run's language, a refusal, a TMDB failure by its kind.

A refusal states the rule it applies, never the value it could not read (ADR-184,
ADR-318); a TMDB read that could not be made is said by its kind, never answered as an
empty list (ADR-303): a refused key is the instance's to fix (ADR-307), a rate limit asks
to wait, anything else is « TMDB did not answer ».
"""

from __future__ import annotations

from typing import Any, Final

from langchain.tools import ToolRuntime

from src.core.i18n import resolve_language
from src.core.i18n_types import Language
from src.domains.agents.context.runtime_context import LiaRuntimeContext, tool_runtime_context
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import handle_tool_exception
from src.domains.connectors.clients.tmdb_client import (
    REASON_RATE_LIMITED,
    REASON_UNAUTHORIZED,
    TmdbError,
)
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.countries import MEDIA_COUNTRIES
from src.domains.media.stream_offers import read_availability
from src.domains.media.works import WorkRef

#: A TMDB failure by its bounded reason; any other reason is « TMDB did not answer ».
_TMDB_FAILURES: Final[dict[str, tuple[ToolErrorCode, str]]] = {
    REASON_UNAUTHORIZED: (ToolErrorCode.CONFIGURATION_ERROR, "TMDB refused the instance's key."),
    REASON_RATE_LIMITED: (ToolErrorCode.RATE_LIMIT_EXCEEDED, "TMDB asks to wait a moment."),
}


def run_language(runtime: ToolRuntime[LiaRuntimeContext, Any] | None) -> Language:
    """The person's language, as the run declares it (else the declared one, ADR-323)."""
    context = tool_runtime_context(runtime)
    return resolve_language(context.language if context is not None else None)


def rejected_input(
    message: str, code: ToolErrorCode = ToolErrorCode.INVALID_INPUT
) -> UnifiedToolOutput:
    """A call refused by a rule; ``message`` states the rule, never the value received."""
    return UnifiedToolOutput.failure(message=message, error_code=code.value)


def asked_country(asked: str | None) -> str | None | UnifiedToolOutput:
    """Normalize an explicit region once for all assistant Media doors, never guess one."""
    code = asked.strip().upper() if asked else None
    if code is not None and code not in MEDIA_COUNTRIES:
        return rejected_input("country must be one of " + ", ".join(sorted(MEDIA_COUNTRIES)))
    return code


def cinema_failure(exc: Exception, tool_name: str) -> UnifiedToolOutput:
    """A TMDB read that could not be made, said by its kind (never an empty list)."""
    if isinstance(exc, CinemaUnavailable):
        return UnifiedToolOutput.failure(
            message="The cinema is not set up on this instance (TMDB).",
            error_code=ToolErrorCode.CONFIGURATION_ERROR.value,
            metadata={"reason": exc.reason},
        )
    if isinstance(exc, TmdbError):
        code, message = _TMDB_FAILURES.get(
            exc.reason, (ToolErrorCode.EXTERNAL_API_ERROR, "TMDB did not answer.")
        )
        return UnifiedToolOutput.failure(
            message=message, error_code=code.value, metadata={"reason": exc.reason}
        )
    return handle_tool_exception(exc, tool_name, None)


async def film_offers(tmdb_id: int, country: str) -> dict[str, object]:
    """Offer failure never withdraws readable film metadata or masquerades as no offers."""
    try:
        offers = await read_availability(WorkRef(kind="movie", tmdb_id=tmdb_id), country=country)
    except TmdbError, CinemaUnavailable:
        return {
            "availability": None,
            "availability_unavailable": True,
            "country": country,
            "kind": "movie",
        }
    return {
        "availability": offers.model_dump(mode="json"),
        "availability_unavailable": False,
        "country": country,
        "kind": "movie",
    }
