"""Field-level semantic evidence, kept beside values rather than rewriting them."""

import re
from collections.abc import Collection, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.registry.value_contracts import SemanticFieldRole, accepted_value_types
from src.domains.agents.semantic.ontology_links import loaded_ontology, relation_paths
from src.domains.agents.semantic.proof_state import (
    SEMANTIC_REGISTRY_PROOFS_KEY as SEMANTIC_REGISTRY_PROOFS_KEY,
)
from src.domains.agents.semantic.proof_state import (
    SEMANTIC_SOURCE_REVISION_KEY as SEMANTIC_SOURCE_REVISION_KEY,
)
from src.domains.agents.semantic.proof_state import (
    SEMANTIC_SOURCE_VALID_AFTER_KEY as SEMANTIC_SOURCE_VALID_AFTER_KEY,
)
from src.domains.agents.semantic.proof_state import (
    SemanticReadProof as SemanticReadProof,
)
from src.domains.agents.semantic.proof_state import (
    effective_registry_proofs,
    effective_source_cutoff,
    effective_source_revision,
)
from src.domains.agents.semantic.proof_state import (
    read_proof_matches as read_proof_matches,
)

ScalarValue = str | int | float | bool | None
BindingStatus = Literal["present", "missing", "declared", "unusable"]

SEMANTIC_VALUE_BINDINGS_KEY = "semantic_value_bindings"
SEMANTIC_SOURCE_OBSERVATIONS_KEY = "semantic_source_observations"
SEMANTIC_SELECTED_SOURCES_KEY = "semantic_selected_sources"
#: Each plan step's tool, by step id: what a ``$steps`` copy is read from (ADR-335).
SEMANTIC_STEP_TOOLS_KEY = "semantic_step_tools"
#: Paths of a call whose chained value means nothing its role accepts, by reference.
SEMANTIC_UNADMITTED_SOURCES_KEY = "semantic_unadmitted_sources"


class SemanticValueBinding(BaseModel):
    """Evidence for one unchanged value at one exact target parameter path.

    A declared output is not an observed value. Sources and account scope are
    independently supplied by the server; a planner-authored binding alone
    cannot authorize an exemption from the person/address guard.
    """

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    path: str
    value: ScalarValue
    semantic_type: str
    source_ref: str
    account_id: str
    status: BindingStatus
    entity_type: str | None = None
    entity_ref: str | None = None
    predicate: str | None = None
    role: str | None = None
    observation_id: str | None = Field(
        default=None, description="Server-owned identity of the exact read supplying this leaf"
    )
    subject: str | None = Field(
        default=None,
        description="The one subject every card of the observed kind describes (own_position)",
    )


def parse_value_bindings(value: object) -> tuple[SemanticValueBinding, ...]:
    """Decode checkpoint/config evidence; malformed observations confer no trust."""
    if not isinstance(value, list | tuple):
        return ()
    bindings: list[SemanticValueBinding] = []
    for item in value:
        try:
            bindings.append(SemanticValueBinding.model_validate(item))
        except ValidationError:
            continue
    return tuple(bindings)


def _binding_matches_scope(
    binding: SemanticValueBinding,
    path: str,
    value: ScalarValue,
    account_id: str | None,
    known_source_refs: Collection[str],
) -> bool:
    """Only a present, scoped, known observation can justify using a value."""
    return (
        binding.status == "present"
        and binding.value is not None
        and binding.path == path
        and type(binding.value) is type(value)
        and binding.value == value
        and bool(account_id)
        and binding.account_id == account_id
        and binding.source_ref in known_source_refs
        and bool(binding.entity_ref)
    )


def binding_satisfies_consumer(
    binding: SemanticValueBinding, semantic_type: str | None, consumer_role: SemanticFieldRole
) -> bool:
    """A grounded value feeds a consumer whose role accepts its declared type.

    The relation the binding claims is checked against the ontology itself: a
    binding saying a contact's ``name`` is a locality relates nothing the ontology
    knows, so forged or stale evidence confers no meaning (ADR-335, 2026-12-06).
    """
    if binding.entity_type is None or not binding.predicate:
        return False
    if binding.semantic_type not in accepted_value_types(consumer_role, semantic_type):
        return False
    relations = relation_paths(loaded_ontology(), binding.entity_type, binding.semantic_type)
    return any(relation.predicate == binding.predicate for relation in relations)


def _binding_matches_observation(
    binding: SemanticValueBinding, observed: SemanticValueBinding | None
) -> bool:
    """A source reference does not authorize relabelling its value or identity."""
    if observed is None or observed.status != "present":
        return False
    facts = (
        "value",
        "semantic_type",
        "source_ref",
        "account_id",
        "entity_type",
        "entity_ref",
        "predicate",
        "role",
        "observation_id",
    )
    return type(binding.value) is type(observed.value) and all(
        getattr(binding, fact) == getattr(observed, fact) for fact in facts
    )


def value_binding_exempts_collision(
    bindings: Sequence[SemanticValueBinding],
    *,
    path: str,
    value: ScalarValue,
    semantic_type: str,
    consumer_role: SemanticFieldRole | None,
    account_id: str | None,
    known_sources: Mapping[str, SemanticValueBinding],
) -> bool:
    """Exempt a textual collision only after independently scoped, grounded evidence."""
    if consumer_role is None:
        return False
    return any(
        _binding_matches_scope(binding, path, value, account_id, known_sources)
        and _binding_matches_observation(binding, known_sources.get(binding.source_ref))
        and binding_satisfies_consumer(binding, semantic_type, consumer_role)
        for binding in bindings
    )


def usable_binding_sources(
    bindings: Sequence[SemanticValueBinding],
    account_id: str,
    known_sources: Mapping[str, SemanticValueBinding],
) -> tuple[SemanticValueBinding, ...]:
    """Observed scalar sources only; declarations and unusable paths never seed a plan."""
    return tuple(
        binding
        for binding in bindings
        if _binding_matches_scope(binding, binding.path, binding.value, account_id, known_sources)
        and _binding_matches_observation(binding, known_sources.get(binding.source_ref))
    )


def source_observation(
    *,
    source_ref: str,
    source_path: str,
    value: ScalarValue,
    present: bool,
    semantic_type: str,
    account_id: str,
    entity_type: str | None = None,
    entity_ref: str | None = None,
    predicate: str | None = None,
    role: str | None = None,
    unusable_paths: Collection[str] = (),
    observations_complete: bool = True,
    observation_id: str | None = None,
    subject: str | None = None,
) -> SemanticValueBinding:
    """Project an observed leaf without changing its value, path or source reference.

    The caller supplies presence from the actual payload. An MCP observation
    declaring the field unusable takes precedence over that payload presence.
    """
    status: BindingStatus = "present" if present and value is not None else "missing"
    if not observations_complete and status == "present":
        status = "declared"
    if _source_path_is_unusable(source_path, unusable_paths):
        status = "unusable"
    return SemanticValueBinding(
        path=source_path,
        value=value,
        semantic_type=semantic_type,
        source_ref=source_ref,
        account_id=account_id,
        status=status,
        entity_type=entity_type,
        entity_ref=entity_ref,
        predicate=predicate,
        role=role,
        observation_id=observation_id,
        subject=subject,
    )


def _source_path_is_unusable(path: str, unusable_paths: Collection[str]) -> bool:
    """A bad array item never poisons its valid siblings; only declared [] is generic."""
    abstract = re.sub(r"\[\d+\]", "[]", path)
    return any(
        candidate == path or ("[]" in candidate and candidate == abstract)
        for candidate in unusable_paths
    )


def parse_source_observations(value: object) -> dict[str, SemanticValueBinding]:
    """Read canonical source observations independently from proposed target bindings."""
    if not isinstance(value, dict):
        return {}
    sources: dict[str, SemanticValueBinding] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            continue
        try:
            observed = SemanticValueBinding.model_validate(item)
        except ValidationError:
            continue
        if observed.source_ref == key:
            sources[key] = observed
    return sources


# The evidence a guarded value is checked against: the canonical fields
# selected this turn, the account the call runs for, their source observations.
type BindingScope = tuple[
    tuple[SemanticValueBinding, ...], str | None, dict[str, SemanticValueBinding]
]


def _current_sources(
    config: Mapping[str, object], values: Mapping[str, object], account_id: str | None
) -> dict[str, SemanticValueBinding]:
    """Check persisted observations against the execution's current proof revision."""
    sources = parse_source_observations(values.get(SEMANTIC_SOURCE_OBSERVATIONS_KEY))
    revision = effective_source_revision(config)
    after_effect = effective_source_cutoff(config) is not None or revision is not None
    proofs = effective_registry_proofs(config)
    return {
        key: _current_observation(source, proofs, account_id, revision, after_effect)
        for key, source in sources.items()
    }


def _current_observation(
    source: SemanticValueBinding,
    proofs: Mapping[str, object],
    account_id: str | None,
    revision: str | None,
    after_effect: bool,
) -> SemanticValueBinding:
    """Keep the declaration while withdrawing only its unsupported presence claim."""
    if source.status != "present":
        return source
    known_revision = not after_effect or revision is not None
    if (
        source.account_id == account_id
        and source.observation_id is not None
        and known_revision
        and read_proof_matches(
            proofs.get(source.entity_ref or ""),
            account_id or "",
            revision,
            observation_id=source.observation_id,
        )
    ):
        return source
    return source.model_copy(update={"status": "declared"})


def binding_account_from_config(config: Mapping[str, object]) -> str | None:
    """The running account is authoritative; offline callers supply config metadata."""
    metadata = config.get("metadata")
    identity = metadata if isinstance(metadata, dict) else {}
    context = runtime_context_if_running()
    account = str(context.user_id) if context is not None else identity.get("user_id")
    return account if isinstance(account, str) else None


def binding_scope_from_config(config: Mapping[str, object]) -> BindingScope:
    """Read serializable server-side binding evidence from a RunnableConfig."""
    configurable = config.get("configurable")
    values = configurable if isinstance(configurable, dict) else {}
    account = binding_account_from_config(config)
    return (
        parse_value_bindings(values.get(SEMANTIC_VALUE_BINDINGS_KEY)),
        account,
        _current_sources(config, values, account),
    )
