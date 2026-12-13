"""Composio, a managed platform of personal MCP servers (ADR-413).

The deployment ceiling and the bounds of the vendor's API. No instance credential: every
call runs on the person's own key, held by their « MCP Composio » connector, and the
vendor bills that account (cost family ``composio``, borne by the person).
"""

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    COMPOSIO_API_BASE_URL_DEFAULT,
    COMPOSIO_CATALOGUE_CACHE_TTL_SECONDS_DEFAULT,
    COMPOSIO_CONNECT_STATE_TTL_SECONDS_DEFAULT,
    COMPOSIO_HTTP_TIMEOUT_SECONDS_DEFAULT,
)


class ComposioSettings(BaseSettings):
    """Deployment ceiling of Composio and the bounds of its API."""

    composio_enabled: bool = Field(
        default=False,
        description=(
            "Capability ceiling (PlatformCapability.COMPOSIO): the « MCP Composio » "
            "connector, its catalogue and its servers."
        ),
    )
    composio_api_base_url: str = Field(
        default=COMPOSIO_API_BASE_URL_DEFAULT,
        description="The vendor's API origin (its MCP endpoints live under it too).",
    )
    composio_http_timeout_seconds: float = Field(
        default=COMPOSIO_HTTP_TIMEOUT_SECONDS_DEFAULT,
        ge=1,
        le=60,
        description="One request to the vendor's API.",
    )
    composio_catalogue_cache_ttl_seconds: int = Field(
        default=COMPOSIO_CATALOGUE_CACHE_TTL_SECONDS_DEFAULT,
        ge=60,
        le=86_400,
        description="How long an account's toolkit catalogue is served from the cache.",
    )
    composio_connect_state_ttl_seconds: int = Field(
        default=COMPOSIO_CONNECT_STATE_TTL_SECONDS_DEFAULT,
        ge=60,
        le=3_600,
        description="How long a Connect Link waits for the person to come back.",
    )
