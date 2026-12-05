"""
Observability configuration module.

Contains settings for:
- OpenTelemetry (OTEL)
- Prometheus
- Langfuse (LLM observability)

Phase: PHASE 2.1 - Config Split
Created: 2025-11-20
"""

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    APP_VERSION_DEFAULT,
    BUILD_DATE_DEFAULT,
    GEOIP_DB_PATH_DEFAULT,
    GIT_COMMIT_SHA_DEFAULT,
    JEV_STATISTICS_FINAL_FLUSH_TIMEOUT_SECONDS_DEFAULT,
    JEV_STATISTICS_FLUSH_INTERVAL_SECONDS_DEFAULT,
    LANGFUSE_FLUSH_INTERVAL_DEFAULT,
    LANGFUSE_SAMPLE_RATE_DEFAULT,
    LIFETIME_METRICS_UPDATE_INTERVAL_SECONDS_DEFAULT,
    OTEL_SERVICE_NAME_DEFAULT,
    PROMETHEUS_METRICS_PORT_DEFAULT,
    WORKER_MEMORY_SAMPLE_INTERVAL_SECONDS_DEFAULT,
)


class ObservabilitySettings(BaseSettings):
    """Observability and monitoring settings."""

    # OpenTelemetry
    otel_exporter_otlp_endpoint: str = Field(
        default="http://tempo:4317",
        description="OTLP exporter endpoint",
    )
    otel_service_name: str = Field(
        default=OTEL_SERVICE_NAME_DEFAULT,
        description="Service name for tracing",
    )

    # Build provenance (audit F030) — injected at build/deploy so a running
    # artifact is precisely identifiable across OTel, Langfuse, /health and logs.
    app_version: str = Field(
        default=APP_VERSION_DEFAULT,
        description="Release version of the running artifact (env APP_VERSION).",
    )
    git_commit_sha: str = Field(
        default=GIT_COMMIT_SHA_DEFAULT,
        validation_alias=AliasChoices("GIT_COMMIT_SHA", "GITHUB_SHA"),
        description="Git commit the artifact was built from (env GIT_COMMIT_SHA/GITHUB_SHA).",
    )
    build_date: str = Field(
        default=BUILD_DATE_DEFAULT,
        description="ISO-8601 UTC build timestamp (env BUILD_DATE).",
    )

    @property
    def build_release(self) -> str:
        """Human-readable ``version+shortsha`` release tag for tracing/Langfuse.

        Falls back to the bare version when the commit SHA was not injected.
        """
        sha = self.git_commit_sha
        if sha and sha != GIT_COMMIT_SHA_DEFAULT:
            return f"{self.app_version}+{sha[:12]}"
        return self.app_version

    # Prometheus
    prometheus_metrics_port: int = Field(
        default=PROMETHEUS_METRICS_PORT_DEFAULT,
        description="Dedicated HTTP-only port for Prometheus metrics scraping",
    )

    # Langfuse - LLM Observability (Phase 6)
    langfuse_enabled: bool = Field(
        default=False,
        description="Enable Langfuse tracing for LLM observability",
    )
    langfuse_host: str = Field(
        default="http://langfuse-web:3000",
        description="Langfuse server URL (self-hosted or cloud)",
    )
    langfuse_public_key: str = Field(
        default="",
        description="Langfuse public key (project identifier)",
    )
    langfuse_secret_key: str = Field(
        default="",
        description="Langfuse secret key (authentication)",
    )
    langfuse_release: str = Field(
        default="",
        description=(
            "Explicit Langfuse release tag. Leave empty to use the build "
            "provenance (build_release = app_version+commit) so deployments are "
            "identifiable instead of a fixed 'development' label (audit F030)."
        ),
    )
    langfuse_sample_rate: float = Field(
        default=LANGFUSE_SAMPLE_RATE_DEFAULT,
        ge=0.0,
        le=1.0,
        description="Sampling rate for traces (0.0-1.0, 1.0 = trace everything)",
    )
    langfuse_flush_interval: int = Field(
        default=LANGFUSE_FLUSH_INTERVAL_DEFAULT,
        ge=1,
        description="Flush interval in seconds (how often to send traces)",
    )
    langfuse_debug: bool = Field(
        default=False,
        description="Enable Langfuse debug mode (logs HTTP requests)",
    )

    # =========================================================================
    # Lifetime Metrics — DB-backed Prometheus gauges
    # =========================================================================
    lifetime_metrics_update_interval: int = Field(
        default=LIFETIME_METRICS_UPDATE_INTERVAL_SECONDS_DEFAULT,
        ge=5,
        description="Sync period in seconds for DB-backed lifetime gauges (tokens, cost)",
    )

    worker_memory_sample_interval: int = Field(
        default=WORKER_MEMORY_SAMPLE_INTERVAL_SECONDS_DEFAULT,
        ge=5,
        description="Seconds between two readings of this worker's resident memory "
        "(lia_worker_memory_bytes, one series per worker process)",
    )

    jev_statistics_flush_interval: int = Field(
        default=JEV_STATISTICS_FLUSH_INTERVAL_SECONDS_DEFAULT,
        ge=5,
        le=600,
        description="Seconds between two writes of this worker's pending JEV statistics "
        "(ADR-374); a crash loses at most one period of counts",
    )
    jev_statistics_final_flush_timeout: float = Field(
        default=JEV_STATISTICS_FINAL_FLUSH_TIMEOUT_SECONDS_DEFAULT,
        ge=0.5,
        le=30.0,
        description="Seconds the last JEV statistics write at shutdown may take at most",
    )

    # =========================================================================
    # GeoIP — IP Geolocation (DB-IP Lite)
    # =========================================================================
    geoip_enabled: bool = Field(
        default=True,
        description="Enable IP geolocation enrichment in logs (requires MMDB file)",
    )
    geoip_db_path: str = Field(
        default=GEOIP_DB_PATH_DEFAULT,
        description="Path to GeoIP MMDB database file (DB-IP Lite City)",
    )
