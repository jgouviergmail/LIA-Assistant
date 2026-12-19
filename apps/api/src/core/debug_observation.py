"""Versioned observation facts; no domain, transport or model dependency.

An event describes a fact already produced by the assistant. Its producer sequence
is local, not a causal clock across workers. Money travels as decimal text in data.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, field_validator

from src.core.constants import DEBUG_OBSERVATION_EVENT_BYTES
from src.core.conversation_source import (
    InvocationSource,
    current_conversation_source,
    current_invocation_source,
)
from src.core.conversation_target import ConversationRef
from src.core.debug_projection import project_observation

ObservationKind = Literal[
    "invocation", "node", "tool", "llm", "extraction", "snapshot", "summary", "gap"
]
ObservationStatus = Literal[
    "running", "waiting", "completed", "not_used", "success", "error", "cancelled", "unknown"
]


class ObservationEvent(BaseModel):
    """One immutable envelope; the sink freezes its bounded data before queuing it."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    schema_version: Literal[1] = Field(default=1, description="Wire contract version.")
    event_id: UUID = Field(description="Stable event identity across transport retries.")
    producer_id: UUID = Field(description="Unique process-local observation producer.")
    sequence: int = Field(strict=True, ge=1, description="Monotonic sequence within that producer.")
    conversation_id: UUID = Field(
        description="Resolved business discussion, never a runtime alias."
    )
    conversation_revision: int = Field(
        strict=True, ge=0, description="Admitted discussion revision."
    )
    run_id: str = Field(min_length=1, max_length=128, description="Existing business run identity.")
    stream_id: str = Field(
        min_length=1, max_length=128, description="Existing invocation identity."
    )
    observed_at: AwareDatetime = Field(description="Aware instant at which the fact was captured.")
    kind: ObservationKind = Field(description="Declared family of observed fact.")
    phase: str = Field(min_length=1, max_length=128, description="Producer's phase or node name.")
    operation_id: str | None = Field(
        default=None, max_length=128, description="Call/step identity if known."
    )
    parent_id: str | None = Field(
        default=None, max_length=128, description="Explicit parent, never inferred."
    )
    status: ObservationStatus = Field(
        default="unknown", description="Explicit result, not transport completion."
    )
    elapsed_ms: float | None = Field(
        default=None, strict=True, ge=0, description="Measured elapsed time; null means unknown."
    )
    availability: Literal["observed", "partial", "unavailable"] = Field(
        default="observed", description="Completeness of this observation, not a business verdict."
    )
    data: dict[str, JsonValue] = Field(
        default_factory=dict, description="Bounded facts; no live mutable references."
    )

    @field_validator("schema_version", mode="before")
    @classmethod
    def require_integer_version(cls, value: object) -> object:
        """Python's True == 1 is not a wire version."""
        if type(value) is not int:
            raise ValueError("An observation version must be an integer")
        return value


FreezeObservation = Callable[[], tuple[str, str, int]]


class ObservationPort(Protocol):
    """Installed by infrastructure; a producer can neither open resources nor wait on them."""

    @property
    def listening(self) -> bool:
        """Whether this worker has a visible scope at all."""
        ...

    def active(self, owner: str, scope: str, *, admin_only: bool = False) -> bool:
        """Ask the local, expiring visibility mirror."""
        ...

    def capture(
        self, owner: str, scope: str, freeze: FreezeObservation, *, admin_only: bool = False
    ) -> bool:
        """Evaluate the copy only if an active viewer and queue capacity still exist."""
        ...


@dataclass(slots=True)
class _ObservationContext:
    source: InvocationSource
    producer: UUID = field(default_factory=uuid4)
    sequence: int = 0


_CONTEXT: ContextVar[_ObservationContext | None] = ContextVar("debug_observation", default=None)
_port: ObservationPort | None = None
_BILLING_OPERATION: ContextVar[str | None] = ContextVar("debug_billing_operation", default=None)


def billing_operation_id() -> str | None:
    """The physical call being billed, without changing its accounting record."""
    return _BILLING_OPERATION.get()


@contextmanager
def billing_operation(operation: UUID | str) -> Iterator[None]:
    """Bind only diagnostic correlation while the existing accountant runs."""
    if not observation_active():
        yield
        return
    token = _BILLING_OPERATION.set(str(operation))
    try:
        yield
    finally:
        _BILLING_OPERATION.reset(token)


def install_observer(port: ObservationPort | None) -> None:
    """Lifespan composition installs a dormant port; tests may explicitly withdraw it."""
    global _port
    _port = port


def chat_observation_scope(target: ConversationRef) -> str:
    """The same coordinate on HTTP authorization and every passive producer."""
    return f"chat:{target.id}:{target.revision}"


def jev_observation_scope(conversation_id: UUID, revision: int) -> str:
    """A discussion generation's JEV view: the native decisions its work makes."""
    return f"jev:{conversation_id}:{revision}"


def is_jev_scope(scope: str) -> bool:
    """Whether a capture scope is a discussion's JEV view rather than its events."""
    return scope.startswith("jev:")


def visible_jev_scope(owner: UUID | str) -> str | None:
    """The visible JEV view a native call made now belongs to, or None.

    A call belongs to the discussion whose work runs it — a turn, or what the turn launched
    after its answer, which keeps the turn's source. Work bound to no discussion (a sweep, a
    meeting, the radio) belongs to none, and a call is never shown in another account's view.

    Args:
        owner: The account the call is made for.

    Returns:
        The discussion's JEV scope while a panel shows it; None otherwise.
    """
    try:
        if _port is None or not _port.listening:
            return None
        target = current_conversation_source()
        if target is None or str(target.owner_id) != str(owner):
            return None
        scope = jev_observation_scope(target.id, target.revision)
        return scope if observer_present(owner, scope) else None
    except Exception:
        # Visibility is optional even when its provider fails.
        return None


def observer_present(owner: UUID | str, scope: str, *, admin_only: bool = False) -> bool:
    """One optional local lookup; a broken observer cannot refuse business work."""
    try:
        return (
            _port is not None
            and _port.listening
            and _port.active(str(owner), scope, admin_only=admin_only)
        )
    except Exception:
        return False


def capture_optional(owner: UUID | str, scope: str, freeze: FreezeObservation) -> bool:
    """Offer an account-scoped native wire fact through the same bounded, passive port."""
    port = _port
    if port is None or not observer_present(owner, scope):
        return False
    try:
        return port.capture(str(owner), scope, freeze)
    except Exception:
        return False


def _visible_source(run_id: str | None, admin_only: bool) -> InvocationSource | None:
    port = _port
    try:
        if port is None or not port.listening:
            return None
        source = current_invocation_source()
        if source is None or (run_id is not None and source.run_id != run_id):
            return None
        target = source.target
        return (
            source
            if port.active(
                str(target.owner_id), chat_observation_scope(target), admin_only=admin_only
            )
            else None
        )
    except Exception:
        # Visibility is optional even when its provider fails.
        return None


def observation_active(run_id: str | None = None, *, admin_only: bool = False) -> bool:
    """Require both the inherited invocation and its currently visible discussion."""
    return _visible_source(run_id, admin_only) is not None


def _admin_viewer(port: ObservationPort, source: InvocationSource) -> bool:
    """Whether the discussion's visible viewer is an administrator, who may read scripts.

    A scope belongs to one account, so its viewers share that account's role; a fact
    copied for an administrator is published to administrator leases only.
    """
    try:
        target = source.target
        return port.active(str(target.owner_id), chat_observation_scope(target), admin_only=True)
    except Exception:
        return False


#: The data budgets tried in turn; a smaller copy replaces one whose envelope overflows.
_DATA_BUDGETS: tuple[int | None, ...] = (
    None,
    DEBUG_OBSERVATION_EVENT_BYTES // 2,
    DEBUG_OBSERVATION_EVENT_BYTES // 4,
)


def _bounded_body(
    facts: object,
    admin: bool,
    envelope: Callable[[dict[str, JsonValue], bool], ObservationEvent],
) -> str:
    """Encode a fact within the event bound, copying it again smaller rather than losing it."""
    body = ""
    for budget in _DATA_BUDGETS:
        projected, partial = project_observation(facts, admin=admin, budget=budget)
        body = envelope(projected, partial).model_dump_json()
        if len(body.encode("utf-8")) <= DEBUG_OBSERVATION_EVENT_BYTES:
            break
    return body


def observe(
    kind: ObservationKind,
    phase: str,
    data: Callable[[], object],
    *,
    run_id: str | None = None,
    status: ObservationStatus = "unknown",
    operation_id: str | None = None,
    parent_id: str | None = None,
    elapsed_ms: float | None = None,
    admin_only: bool = False,
) -> bool:
    """Offer existing facts. Hidden, expired, foreign and saturated observations copy nothing."""
    port = _port
    source = _visible_source(run_id, admin_only)
    if source is None or port is None:
        return False
    admin = admin_only or _admin_viewer(port, source)

    def freeze() -> tuple[str, str, int]:
        facts = data()
        context = _CONTEXT.get()
        if context is None or context.source is not source:
            context = _ObservationContext(source)
            _CONTEXT.set(context)
        context.sequence += 1
        producer, sequence, observed_at = context.producer, context.sequence, datetime.now(UTC)

        def envelope(projected: dict[str, JsonValue], partial: bool) -> ObservationEvent:
            return ObservationEvent(
                event_id=uuid4(),
                producer_id=producer,
                sequence=sequence,
                conversation_id=source.target.id,
                conversation_revision=source.target.revision,
                run_id=source.run_id,
                stream_id=source.stream_id,
                observed_at=observed_at,
                kind=kind,
                phase=phase,
                status=status,
                operation_id=operation_id,
                parent_id=parent_id,
                elapsed_ms=elapsed_ms,
                availability="partial" if partial else "observed",
                data=projected,
            )

        return _bounded_body(facts, admin, envelope), str(producer), sequence

    try:
        return port.capture(
            str(source.target.owner_id),
            chat_observation_scope(source.target),
            freeze,
            admin_only=admin,
        )
    except Exception:
        return False
