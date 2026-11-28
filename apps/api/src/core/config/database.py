"""
Database configuration module.

Contains settings for:
- PostgreSQL (connection URL, pool size)
- Redis (connection URL, session/cache DBs)
- LLM caching configuration

Phase: PHASE 2.1 - Config Split
Created: 2025-11-20
"""

from pydantic import Field, PostgresDsn, RedisDsn, ValidationInfo, field_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    DATABASE_CONNECT_TIMEOUT_DEFAULT,
    DATABASE_IDLE_IN_TRANSACTION_TIMEOUT_MS_DEFAULT,
    DATABASE_LOCK_TIMEOUT_MS_DEFAULT,
    DATABASE_MAX_CONNECTIONS_DEFAULT,
    DATABASE_MAX_OVERFLOW_DEFAULT,
    DATABASE_POOL_RECYCLE_DEFAULT,
    DATABASE_POOL_SIZE_DEFAULT,
    DATABASE_POOL_TIMEOUT_DEFAULT,
    DATABASE_RESERVED_CONNECTIONS_DEFAULT,
    LANGGRAPH_CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
    LANGGRAPH_CHECKPOINT_POOL_MIN_SIZE_DEFAULT,
    LANGGRAPH_STORE_POOL_MAX_SIZE_DEFAULT,
    LANGGRAPH_STORE_POOL_MIN_SIZE_DEFAULT,
    LLM_CACHE_TTL_SECONDS_DEFAULT,
    REDIS_CACHE_DB,
    REDIS_CONVERSATION_ID_TTL_SECONDS_DEFAULT,
    REDIS_HEALTH_CHECK_INTERVAL_DEFAULT,
    REDIS_MAX_CONNECTIONS_DEFAULT,
    REDIS_SESSION_DB,
    REDIS_SOCKET_CONNECT_TIMEOUT_DEFAULT,
    REDIS_SOCKET_TIMEOUT_DEFAULT,
    WEB_CONCURRENCY_DEFAULT,
)


class DatabaseSettings(BaseSettings):
    """Database and caching settings."""

    # Database
    database_url: PostgresDsn = Field(
        ...,
        description="PostgreSQL connection URL with asyncpg driver",
    )
    database_pool_size: int = Field(
        default=DATABASE_POOL_SIZE_DEFAULT,
        description="DB connection pool size (persistent connections)",
    )
    database_max_overflow: int = Field(
        default=DATABASE_MAX_OVERFLOW_DEFAULT,
        description="DB max overflow connections (burst capacity)",
    )
    database_pool_timeout: int = Field(
        default=DATABASE_POOL_TIMEOUT_DEFAULT,
        description="Seconds to wait for connection before TimeoutError",
    )
    database_pool_recycle: int = Field(
        default=DATABASE_POOL_RECYCLE_DEFAULT,
        description="Recycle connections after N seconds (avoid stale connections)",
    )
    database_connect_timeout: int = Field(
        default=DATABASE_CONNECT_TIMEOUT_DEFAULT,
        ge=2,
        description=(
            "Seconds psycopg waits to ESTABLISH a single connection "
            "(connect_timeout). Bounds a stalled TCP handshake (e.g. a freshly "
            "published Docker port black-holing the SYN) with an explicit "
            "policy instead of kernel TCP behavior (LangGraph pools)."
        ),
    )

    # Server-side bounds of the application engine (audit AC-028, ADR-304). They
    # travel as connection settings, so a transaction's own ``SET LOCAL`` still
    # tightens one for itself (the OAuth refresh door does). The migration engine
    # and the LangGraph pools do not carry them.
    database_lock_timeout_ms: int = Field(
        default=DATABASE_LOCK_TIMEOUT_MS_DEFAULT,
        ge=0,
        le=600_000,
        description=(
            "Longest a statement of the application waits for a lock, in milliseconds "
            "(PostgreSQL lock_timeout; 0 = leave the server's own setting). Past it the "
            "statement fails with SQLSTATE 55P03 instead of waiting as long as the holder."
        ),
    )
    database_idle_in_transaction_timeout_ms: int = Field(
        default=DATABASE_IDLE_IN_TRANSACTION_TIMEOUT_MS_DEFAULT,
        ge=0,
        le=3_600_000,
        description=(
            "Longest a session of the application may sit idle inside a transaction, in "
            "milliseconds (PostgreSQL idle_in_transaction_session_timeout; 0 = leave the "
            "server's own setting). Past it the server ends the session: a transaction "
            "held open across a network call (ADR-304) no longer pins a connection."
        ),
    )

    # Connection-budget invariant inputs (F004). The worst-case burst across all
    # workers must fit under database_max_connections; enforce_connection_budget()
    # checks this at startup (fail-fast in production, warn in development).
    database_max_connections: int = Field(
        default=DATABASE_MAX_CONNECTIONS_DEFAULT,
        ge=1,
        description="PostgreSQL server max_connections — the hard ceiling the pool budget must fit under.",
    )
    database_reserved_connections: int = Field(
        default=DATABASE_RESERVED_CONNECTIONS_DEFAULT,
        ge=0,
        description="Connections reserved outside the app pools (superuser + exporters).",
    )
    web_concurrency: int = Field(
        default=WEB_CONCURRENCY_DEFAULT,
        ge=1,
        description="uvicorn worker processes (env WEB_CONCURRENCY) — each worker has its own pools.",
    )

    # LangGraph PostgreSQL pools (checkpointer + store, per worker — ADR-111).
    # Sizing rationale and the global connection budget vs postgres
    # max_connections live next to the defaults in src/core/constants.py.
    langgraph_checkpoint_pool_min_size: int = Field(
        default=LANGGRAPH_CHECKPOINT_POOL_MIN_SIZE_DEFAULT,
        ge=1,
        le=100,
        description="Persistent connections of the LangGraph checkpointer pool (per worker)",
    )
    langgraph_checkpoint_pool_max_size: int = Field(
        default=LANGGRAPH_CHECKPOINT_POOL_MAX_SIZE_DEFAULT,
        ge=1,
        le=100,
        description=(
            "Max connections of the LangGraph checkpointer pool (per worker); "
            "1 reproduces the former fully-serialized single-connection behavior"
        ),
    )
    langgraph_store_pool_min_size: int = Field(
        default=LANGGRAPH_STORE_POOL_MIN_SIZE_DEFAULT,
        ge=1,
        le=100,
        description="Persistent connections of the LangGraph store pool (per worker)",
    )
    langgraph_store_pool_max_size: int = Field(
        default=LANGGRAPH_STORE_POOL_MAX_SIZE_DEFAULT,
        ge=1,
        le=100,
        description="Max connections of the LangGraph store pool (per worker)",
    )

    @field_validator("langgraph_checkpoint_pool_max_size", "langgraph_store_pool_max_size")
    @classmethod
    def _validate_langgraph_pool_max_ge_min(cls, v: int, info: ValidationInfo) -> int:
        """Validate that each LangGraph pool max_size is >= its min_size.

        Args:
            v: The max_size value being validated.
            info: Validation context exposing already-validated fields.

        Returns:
            The validated max_size value.

        Raises:
            ValueError: If max_size is lower than the matching min_size.
        """
        min_field = str(info.field_name).replace("_max_size", "_min_size")
        min_value = info.data.get(min_field)
        if min_value is not None and v < min_value:
            raise ValueError(f"{info.field_name} ({v}) must be >= {min_field} ({min_value})")
        return v

    # Redis
    redis_url: RedisDsn = Field(..., description="Redis connection URL")
    redis_session_db: int = Field(default=REDIS_SESSION_DB, description="Redis DB for sessions")
    redis_cache_db: int = Field(default=REDIS_CACHE_DB, description="Redis DB for cache")
    # Redis connection pool settings
    redis_max_connections: int = Field(
        default=REDIS_MAX_CONNECTIONS_DEFAULT,
        description="Max connections per Redis pool",
    )
    redis_socket_timeout: int = Field(
        default=REDIS_SOCKET_TIMEOUT_DEFAULT,
        description="Seconds before closing idle Redis connection",
    )
    redis_socket_connect_timeout: int = Field(
        default=REDIS_SOCKET_CONNECT_TIMEOUT_DEFAULT,
        description="Seconds to wait for Redis connection (fail-fast)",
    )
    redis_health_check_interval: int = Field(
        default=REDIS_HEALTH_CHECK_INTERVAL_DEFAULT,
        description="Seconds between Redis PING health checks",
    )

    # LLM Caching (Phase 3.2.8.2)
    llm_cache_enabled: bool = Field(
        default=True,
        description=(
            "Cache the LLM calls decorated with cache_llm_response (the semantic pivot), "
            "read when each call runs"
        ),
    )
    llm_cache_ttl_seconds: int = Field(
        default=LLM_CACHE_TTL_SECONDS_DEFAULT,
        ge=60,
        le=3600,
        description="Lifetime of a cached LLM response in seconds, read when each call runs",
    )

    # Conversation ID Cache (PERF 2026-01-13)
    conversation_id_cache_ttl_seconds: int = Field(
        default=REDIS_CONVERSATION_ID_TTL_SECONDS_DEFAULT,
        ge=60,
        le=3600,
        description="Conversation ID cache TTL in seconds (avoids DB lookup per request)",
    )
