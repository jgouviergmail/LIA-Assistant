"""Execution-local proof clocks for admitted or replayed effects and qualified reads."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, NamedTuple, Protocol
from uuid import uuid4

from langchain_core.runnables import RunnableConfig

from src.core.content_source import ContentSourceIdentity, content_source_scope
from src.core.tool_outcome import explicit_success
from src.domains.agents.data_registry.cache_provenance import result_cache_status
from src.domains.agents.data_registry.merge import with_read_epochs
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.registry.tool_read_policy import is_pure_read_tool
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.observation_clock import observation_bounds
from src.domains.agents.semantic.proof_state import (
    SEMANTIC_PROOF_CLOCK_KEY,
    SEMANTIC_REGISTRY_PROOFS_KEY,
    SEMANTIC_SOURCE_REVISION_KEY,
    SEMANTIC_SOURCE_VALID_AFTER_KEY,
    ProofClock,
    SemanticReadProof,
    proof_clock_from_config,
)
from src.domains.agents.semantic.proof_state import (
    effective_registry_proofs as effective_registry_proofs,
)
from src.domains.agents.semantic.proof_state import (
    effective_source_cutoff as effective_source_cutoff,
)
from src.domains.agents.semantic.proof_state import (
    effective_source_revision as effective_source_revision,
)
from src.domains.agents.semantic.value_bindings import (
    SEMANTIC_STEP_TOOLS_KEY,
    binding_account_from_config,
)


@dataclass
class ProofWindow:
    """An invocation's read window, owned by one executor and one account."""

    clock: ProofClock
    account_id: str
    revision: str | None = None
    read: bool = False
    usable: bool = True
    source_tool: str = ""
    capability_revisions: dict[str, int] = field(default_factory=dict)
    connector_sources: list[ContentSourceIdentity] = field(default_factory=list)
    config: RunnableConfig = field(default_factory=RunnableConfig)

    def begin_read(self) -> None:
        if not self.read:
            self.revision = self.clock["revision"]
        self.read = True
        self.end_read()

    def end_read(self) -> None:
        self.usable = (
            self.usable and self.clock["active"] == 0 and self.revision == self.clock["revision"]
        )

    def proof(self) -> SemanticReadProof:
        self.end_read()
        return SemanticReadProof(
            revision=self.revision,
            usable=self.read and self.usable and bool(self.account_id),
            account_id=self.account_id,
            source_tool=self.source_tool,
            observation_id=uuid4().hex,
            capability_revisions=dict(self.capability_revisions),
            connector_sources=list(self.connector_sources),
        )


_ACTIVE_WINDOW: ContextVar[ProofWindow | None] = ContextVar("semantic_proof_window", default=None)

#: The effect epoch of a reading made before any effect was admitted (``read_epochs``).
READ_EPOCH_ORIGIN = "origin"


def active_proof_config() -> RunnableConfig | None:
    """Expose the invocation owner's config without retaining another request's state."""
    window = _ACTIVE_WINDOW.get()
    return window.config if window is not None else None


def plan_proof_config(
    config: RunnableConfig, *, step_tools: Mapping[str, str] | None = None
) -> RunnableConfig:
    """Copy request config and give only this plan a shared JSON-compatible clock.

    Args:
        config: The request's config.
        step_tools: Each step's tool, by step id, when a plan runs: a reference to a
            step's structured copy is judged by its producer's declarations (ADR-335).

    Returns:
        The plan's own config.
    """
    configurable = dict(config.get("configurable") or {})
    configurable[SEMANTIC_PROOF_CLOCK_KEY] = ProofClock(
        valid_after=effective_source_cutoff(config),
        revision=effective_source_revision(config),
        active=0,
        proofs=effective_registry_proofs(config),
    )
    if step_tools is not None:
        configurable[SEMANTIC_STEP_TOOLS_KEY] = dict(step_tools)
    return {**config, "configurable": configurable, "metadata": dict(config.get("metadata") or {})}


class ExecutionEvidenceSource(Protocol):
    """A finished plan execution, as far as its proofs go (``ParallelExecutionResult``)."""

    semantic_registry_proofs: dict[str, dict[str, object]]
    semantic_source_revision: str | None
    semantic_source_valid_after: str | None


def execution_evidence(result: ExecutionEvidenceSource) -> dict[str, object]:
    """What one plan execution proved about the cards it produced, as state keeps it.

    Args:
        result: The finished execution.

    Returns:
        Its proofs, revision and cutoff, under the keys a config carries them.
    """
    return {
        SEMANTIC_REGISTRY_PROOFS_KEY: dict(result.semantic_registry_proofs),
        SEMANTIC_SOURCE_REVISION_KEY: result.semantic_source_revision,
        SEMANTIC_SOURCE_VALID_AFTER_KEY: result.semantic_source_valid_after,
    }


def config_with_execution_evidence(
    config: RunnableConfig, evidence: Mapping[str, object] | None
) -> RunnableConfig:
    """The config of a plan resuming from an earlier pass of the same plan.

    ADR-335 amendment 2026-12-06, measured on the real replay: a plan whose lookups
    run first (« which one? », the FOR_EACH count) files their reads in that pass's
    own clock, then resumes from their results. Its next clock starts from this
    config (``plan_proof_config``): without the first pass's evidence, every card it
    produced is unproven, and a FOR_EACH item chained from one is refused.

    Args:
        config: The plan's config.
        evidence: ``execution_evidence`` of the earlier pass; None or empty when none ran.

    Returns:
        The config carrying the earlier pass's proofs beside its own, at its revision.
    """
    if not evidence:
        return config
    configurable = dict(config.get("configurable") or {})
    proofs = effective_registry_proofs(config)
    earlier = evidence.get(SEMANTIC_REGISTRY_PROOFS_KEY)
    if isinstance(earlier, Mapping):
        proofs.update(
            {key: dict(value) for key, value in earlier.items() if isinstance(value, dict)}
        )
    # The next plan entry builds its own clock from these, never from a private one.
    configurable.pop(SEMANTIC_PROOF_CLOCK_KEY, None)
    configurable[SEMANTIC_REGISTRY_PROOFS_KEY] = proofs
    revision = evidence.get(SEMANTIC_SOURCE_REVISION_KEY)
    configurable[SEMANTIC_SOURCE_REVISION_KEY] = revision if isinstance(revision, str) else None
    cutoff = evidence.get(SEMANTIC_SOURCE_VALID_AFTER_KEY)
    if isinstance(cutoff, str):
        configurable[SEMANTIC_SOURCE_VALID_AFTER_KEY] = cutoff
    else:
        configurable.pop(SEMANTIC_SOURCE_VALID_AFTER_KEY, None)
    return {**config, "configurable": configurable}


def record_registry_proofs(
    window: ProofWindow,
    registry: Mapping[str, object],
    *,
    result: object,
    source_ids: Mapping[str, str] | None = None,
) -> dict[str, dict[str, object]]:
    """File provenance for projected ids while preserving card timestamps and payloads."""
    observed = window.proof()
    succeeded = explicit_success(result)
    added: dict[str, dict[str, object]] = {}
    for item_id, item in registry.items():
        source_id = source_ids.get(item_id, "") if source_ids is not None else item_id
        cache_status = result_cache_status(result, source_id)
        usable = observed.usable and succeeded and bool(source_id) and cache_status != "invalid"
        if observed.revision is not None and cache_status != "uncached":
            usable = False
        raw = item.model_dump(mode="python") if isinstance(item, RegistryItem) else item
        meta = raw.get("meta") if isinstance(raw, dict) else None
        bounds = observation_bounds(meta) if isinstance(meta, dict) else None
        added[item_id] = observed.model_copy(
            update={
                "usable": usable and bounds is not None,
                "observed_at": bounds[0] if bounds else None,
                "expires_at": bounds[1] if bounds else None,
            }
        ).model_dump(mode="json")
    window.clock["proofs"].update(added)
    return added


def read_epochs(window: ProofWindow, proofs: Mapping[str, Mapping[str, object]]) -> dict[str, str]:
    """The effect epoch of each clean reading, judged by the proof just filed for it.

    A reading's epoch is the cutoff of the last effect admitted before it (the
    clock's ``valid_after``), ``READ_EPOCH_ORIGIN`` before any. Only a usable
    proof earns one: a reading that overlapped an effect, failed, or came from a
    cache an effect may have staled has none, and its card never stands in for
    another reading of its item (``data_registry/merge.py``). Called right after
    ``record_registry_proofs``, with no await between, so both see one clock.

    Args:
        window: The invocation's proof window, whose clock the readings ran under.
        proofs: The proofs ``record_registry_proofs`` filed, by item id.

    Returns:
        Item id → epoch, for the clean readings only.
    """
    epoch = window.clock["valid_after"] or READ_EPOCH_ORIGIN
    return {item_id: epoch for item_id, proof in proofs.items() if proof.get("usable") is True}


class FiledReadings(NamedTuple):
    """The proofs filed for one invocation's readings, and the readings themselves."""

    proofs: dict[str, dict[str, object]]
    registry: dict[str, Any] | None


def file_readings(
    window: ProofWindow,
    registry: Mapping[str, Any] | None,
    *,
    result: object,
    source_ids: Mapping[str, str] | None = None,
) -> FiledReadings:
    """File each reading's proof, then stamp each clean reading with its effect epoch.

    The one funnel both engines call once a tool has run (ADR-022 amendment
    2026-12-04): the epoch is judged by the very proof just filed.

    Args:
        window: The invocation's proof window.
        registry: The readings the invocation produced, or None.
        result: The tool's raw result (its explicit success, its cache status).
        source_ids: Projected id → the source id the tool reported, if re-identified.

    Returns:
        The proofs filed, and the readings stamped (None when there were none).
    """
    proofs = record_registry_proofs(window, registry or {}, result=result, source_ids=source_ids)
    if registry is None:
        return FiledReadings(proofs, None)
    return FiledReadings(proofs, with_read_epochs(registry, read_epochs(window, proofs)))


def _changes_proof(tool_name: str, policy: str | None) -> bool:
    manifest = available_manifest(tool_name)
    if manifest is not None and manifest.delegates_execution:
        return True
    if policy in {"read", "draft"}:
        return False
    return not (policy is None and manifest is not None and is_pure_read_tool(manifest))


def _advance_proof(clock: ProofClock) -> None:
    """Withdraw previous proof independently of wall-clock precision or direction."""
    clock["revision"] = uuid4().hex
    clock["valid_after"] = datetime.now(UTC).isoformat()


def withdraw_replayed_effect_proof() -> None:
    """A retained or uncertain ledger act cannot authorize the checkpoint's old reads.

    Serving a claim executes nothing: only the proof revision advances, never the
    active-work counter. The caller remains responsible for the claim's authority.
    """
    window = _ACTIVE_WINDOW.get()
    if window is not None:
        _advance_proof(window.clock)


@contextmanager
def plan_proof_scope(config: RunnableConfig) -> Iterator[ProofWindow]:
    """Publish this execution's clock without declaring that an effect occurred."""
    clock = proof_clock_from_config(config)
    if clock is None:
        config = plan_proof_config(config)
        clock = proof_clock_from_config(config)
    assert clock is not None
    account_id = binding_account_from_config(config)
    window = ProofWindow(clock, account_id or "", config=config)
    token = _ACTIVE_WINDOW.set(window)
    try:
        with content_source_scope(window.connector_sources.append):
            yield window
    finally:
        _ACTIVE_WINDOW.reset(token)


@contextmanager
def effect_proof_scope(
    tool_name: str,
    policy: str | None,
    *,
    capability_revisions: Mapping[str, int] | None = None,
) -> Iterator[None]:
    """Surround only admitted work, including failure, timeout and cancellation.

    The invocation door calls this after authorization and deduplication. Draft
    preparation keeps proof; the draft executor enters with policy ``confirm``.
    Historical registry cards are never removed or rewritten.
    """
    window = _ACTIVE_WINDOW.get()
    if window is None:
        yield
        return
    clock = window.clock
    if not _changes_proof(tool_name, policy):
        if policy != "draft":
            window.source_tool = tool_name
            window.capability_revisions = dict(capability_revisions or {})
            window.begin_read()
        try:
            yield
        finally:
            window.end_read()
        return
    clock["active"] += 1
    _advance_proof(clock)
    try:
        yield
    finally:
        clock["active"] -= 1
        _advance_proof(clock)
