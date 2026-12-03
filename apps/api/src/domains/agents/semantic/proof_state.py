"""Serializable execution proof state, read consistently by every semantic consumer."""

from collections.abc import Mapping
from typing import TypedDict, TypeGuard

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.content_source import ContentSourceIdentity
from src.domains.agents.semantic.observation_clock import observation_is_current

SEMANTIC_SOURCE_VALID_AFTER_KEY = "semantic_source_valid_after"
SEMANTIC_SOURCE_REVISION_KEY = "semantic_source_revision"
SEMANTIC_REGISTRY_PROOFS_KEY = "semantic_registry_proofs"
SEMANTIC_PROOF_CLOCK_KEY = "_semantic_plan_proof_clock"


class SemanticReadProof(BaseModel):
    """Server-owned read provenance, checkpointed beside cards and never displayed."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    revision: str | None = Field(description="Effect revision throughout the admitted reading")
    usable: bool = Field(description="The reading overlapped no admitted effect")
    account_id: str = Field(description="Owner of the execution that observed this value")
    source_tool: str = Field(default="", description="Actual admitted producer of the reading")
    observation_id: str = Field(
        default="", description="Opaque identity of this particular reading"
    )
    capability_revisions: dict[str, int] = Field(
        default_factory=dict, description="Operator generations captured at source admission"
    )
    connector_sources: list[ContentSourceIdentity] = Field(
        default_factory=list, description="Actual connector accounts observed during this read"
    )
    observed_at: str | None = Field(
        default=None, description="Actual registry observation timestamp"
    )
    expires_at: str | None = Field(default=None, description="Declared source TTL deadline, if any")


def read_proof_matches(
    value: object,
    account_id: str,
    revision: str | None,
    *,
    source_tool: str | None = None,
    observation_id: str | None = None,
) -> bool:
    """Absent, malformed or cross-account provenance grants no freshness."""
    try:
        proof = SemanticReadProof.model_validate(value)
    except ValidationError:
        return False
    return (
        proof.usable
        and bool(proof.source_tool)
        and bool(proof.observation_id)
        and proof.account_id == account_id
        and proof.revision == revision
        and observation_is_current(proof.observed_at, proof.expires_at)
        and (source_tool is None or proof.source_tool == source_tool)
        and (observation_id is None or proof.observation_id == observation_id)
    )


class ProofClock(TypedDict):
    valid_after: str | None
    revision: str | None
    active: int
    proofs: dict[str, dict[str, object]]


def _is_clock(value: object) -> TypeGuard[ProofClock]:
    return (
        isinstance(value, dict)
        and {"active", "proofs", "revision", "valid_after"}.issubset(value)
        and type(value.get("active")) is int
        and value["active"] >= 0
        and isinstance(value.get("proofs"), dict)
        and (value.get("revision") is None or isinstance(value.get("revision"), str))
        and (value.get("valid_after") is None or isinstance(value.get("valid_after"), str))
    )


def effective_source_cutoff(config: Mapping[str, object]) -> str | None:
    """Read the latest plan-local mutation bound immediately before observation."""
    configurable = _configurable(config)
    clock = proof_clock_from_config(config)
    cutoff = (
        clock["valid_after"]
        if clock is not None
        else configurable.get(SEMANTIC_SOURCE_VALID_AFTER_KEY)
    )
    return cutoff if isinstance(cutoff, str) else None


def effective_source_revision(config: Mapping[str, object]) -> str | None:
    """An old cutoff without provenance denies old cards until a new reading."""
    configurable = _configurable(config)
    clock: object = configurable.get(SEMANTIC_PROOF_CLOCK_KEY)
    revision = (
        clock["revision"] if _is_clock(clock) else configurable.get(SEMANTIC_SOURCE_REVISION_KEY)
    )
    if isinstance(revision, str) and revision:
        return revision
    cutoff = effective_source_cutoff(config)
    return "legacy:" + cutoff if cutoff is not None else None


def effective_registry_proofs(config: Mapping[str, object]) -> dict[str, dict[str, object]]:
    """Copy the execution's accumulated sidecar, never the historical cards."""
    configurable = _configurable(config)
    clock: object = configurable.get(SEMANTIC_PROOF_CLOCK_KEY)
    value: object = (
        clock["proofs"] if _is_clock(clock) else configurable.get(SEMANTIC_REGISTRY_PROOFS_KEY)
    )
    if not isinstance(value, dict):
        return {}
    return {
        key: dict(item)
        for key, item in value.items()
        if isinstance(key, str)
        and isinstance(item, dict)
        and all(isinstance(name, str) for name in item)
    }


def _configurable(config: Mapping[str, object]) -> Mapping[str, object]:
    value = config.get("configurable")
    return value if isinstance(value, dict) else {}


def proof_clock_from_config(config: Mapping[str, object]) -> ProofClock | None:
    """Return the live owner clock only when its serialized structure is valid."""
    value = _configurable(config).get(SEMANTIC_PROOF_CLOCK_KEY)
    return value if _is_clock(value) else None
