"""Request schemas for the product telemetry ingestion endpoint (Phase 4).

Everything is bounded by construction — no free text ever reaches the database,
a Prometheus label or a log line. Five item kinds share one polymorphic shape:
funnel events (DB rows); search telemetry, Web Vitals and journey timings
(Prometheus only); refused answers (a counter and one log line, the path a page
names being filed as the server's own route template).
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from src.domains.product.constants import (
    ANSWER_REFUSAL_CODE_PATTERN,
    ANSWER_REFUSAL_METHODS,
    ANSWER_REFUSAL_PART_PATTERN,
    ANSWER_REFUSAL_PATH_MAX_CHARS,
    CLIENT_EVENT_TYPES,
    CLIENT_TIMING_METRICS,
    SEARCH_OUTCOMES,
    SEARCH_SURFACES,
    WEB_VITAL_RATIO_METRICS,
    WEB_VITAL_SECONDS_METRICS,
)

MAX_EVENTS_PER_BATCH = 20


class ClientEventItem(BaseModel):
    """One telemetry item — exactly one of the five bounded kinds.

    Attributes:
        kind: Item discriminator (funnel event, search, web vital, journey timing,
            refused answer).
        event_type: Bounded ``CLIENT_EVENT_TYPES`` value (kind=event).
        surface: Bounded search surface (kind=search).
        outcome: Bounded search outcome (kind=search).
        metric: Bounded Web Vital name (kind=vital) or journey timing name
            (kind=timing, ``CLIENT_TIMING_METRICS``).
        value: The measurement — seconds for LCP and every timing, unitless for
            CLS; capped to reject garbage.
        method: Bounded HTTP method of the request whose answer the page refused
            (kind=refusal).
        path: The path that request named (kind=refusal). The one field a page
            writes freely: it is resolved to the server's own route template and
            neither stored, logged nor labelled as sent.
        code: The validator's issue code (kind=refusal): a bounded token.
        part: The reader that refused a nested part of the answer (kind=refusal),
            when several readers share one answer: a bounded token.
    """

    kind: Literal["event", "search", "vital", "timing", "refusal"] = Field(
        description=(
            "Item discriminator: funnel event, search telemetry, Web Vital, timing "
            "or refused answer."
        )
    )
    event_type: str | None = Field(
        default=None, description="Bounded client event type (kind=event)."
    )
    surface: str | None = Field(default=None, description="Bounded search surface (kind=search).")
    outcome: str | None = Field(default=None, description="Bounded search outcome (kind=search).")
    metric: str | None = Field(
        default=None, description="Bounded Web Vital (kind=vital) or timing (kind=timing) name."
    )
    value: float | None = Field(
        default=None,
        ge=0,
        le=120,
        description="Seconds (LCP, every timing) or ratio (CLS).",
    )
    method: str | None = Field(
        default=None, description="Bounded HTTP method of the refused answer (kind=refusal)."
    )
    path: str | None = Field(
        default=None,
        max_length=ANSWER_REFUSAL_PATH_MAX_CHARS,
        description="Path the page requested (kind=refusal); filed as the server's own template.",
    )
    code: str | None = Field(
        default=None,
        pattern=ANSWER_REFUSAL_CODE_PATTERN,
        description="The validator's issue code (kind=refusal): logged, never a label.",
    )
    part: str | None = Field(
        default=None,
        pattern=ANSWER_REFUSAL_PART_PATTERN,
        description="The reader that refused a nested part (kind=refusal): logged, never a label.",
    )

    @field_validator("method")
    @classmethod
    def _bounded_method(cls, v: str | None) -> str | None:
        if v is not None and v not in ANSWER_REFUSAL_METHODS:
            raise ValueError(f"unknown method '{v}'")
        return v

    @field_validator("event_type")
    @classmethod
    def _bounded_event_type(cls, v: str | None) -> str | None:
        if v is not None and v not in {e.value for e in CLIENT_EVENT_TYPES}:
            raise ValueError(f"unknown event_type '{v}'")
        return v

    @field_validator("surface")
    @classmethod
    def _bounded_surface(cls, v: str | None) -> str | None:
        if v is not None and v not in SEARCH_SURFACES:
            raise ValueError(f"unknown surface '{v}'")
        return v

    @field_validator("outcome")
    @classmethod
    def _bounded_outcome(cls, v: str | None) -> str | None:
        if v is not None and v not in SEARCH_OUTCOMES:
            raise ValueError(f"unknown outcome '{v}'")
        return v

    @field_validator("metric")
    @classmethod
    def _bounded_metric(cls, v: str | None) -> str | None:
        known = WEB_VITAL_SECONDS_METRICS | WEB_VITAL_RATIO_METRICS | CLIENT_TIMING_METRICS
        if v is not None and v not in known:
            raise ValueError(f"unknown metric '{v}'")
        return v


class ClientEventBatch(BaseModel):
    """Batch envelope for the ingestion endpoint.

    Attributes:
        events: Bounded telemetry items (at most ``MAX_EVENTS_PER_BATCH``).
    """

    events: list[ClientEventItem] = Field(
        min_length=1,
        max_length=MAX_EVENTS_PER_BATCH,
        description="Telemetry items — bounded, nothing a page writes is kept as sent.",
    )


class ClientEventAck(BaseModel):
    """Ingestion acknowledgement.

    Attributes:
        accepted: Number of items accepted.
        dropped: Number of items dropped (unauthorized kind for anonymous
            callers, or incomplete items) — dropping is silent by design,
            telemetry must never surface errors to the UX.
    """

    accepted: int = Field(description="Items accepted.")
    dropped: int = Field(description="Items silently dropped.")
