"""Observe typed registry leaves and bind arguments without rewriting either value."""

import re
from collections.abc import Iterator, Mapping

from langchain_core.runnables import RunnableConfig

from src.domains.agents.data_registry.models import RegistryItem, RegistryItemType
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.semantic.argument_values import semantic_argument_values
from src.domains.agents.semantic.card_entities import CARD_ENTITIES, card_kind
from src.domains.agents.semantic.manifest_semantics import available_manifest, available_manifests
from src.domains.agents.semantic.observation_clock import observation_bounds, observation_is_current
from src.domains.agents.semantic.ontology_links import RelationPath, loaded_ontology
from src.domains.agents.semantic.plan_proof_scope import (
    effective_registry_proofs,
    effective_source_cutoff,
    effective_source_revision,
)
from src.domains.agents.semantic.source_grounding import (
    card_field_path,
    output_relation,
    role_value_types,
)
from src.domains.agents.semantic.type_registry import TypeRegistry
from src.domains.agents.semantic.value_bindings import (
    SEMANTIC_REGISTRY_PROOFS_KEY,
    SEMANTIC_SELECTED_SOURCES_KEY,
    SEMANTIC_SOURCE_OBSERVATIONS_KEY,
    SEMANTIC_SOURCE_REVISION_KEY,
    SEMANTIC_SOURCE_VALID_AFTER_KEY,
    SEMANTIC_VALUE_BINDINGS_KEY,
    ScalarValue,
    SemanticValueBinding,
    binding_satisfies_consumer,
    binding_scope_from_config,
    read_proof_matches,
    source_observation,
)

_PART = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)(\[\])?")


def _item_dict(value: object) -> Mapping[str, object]:
    if isinstance(value, RegistryItem):
        item: dict[str, object] = value.model_dump(mode="python")
        return item
    return value if isinstance(value, dict) else {}


def _walk_leaf(
    payload: object, parts: tuple[str, ...], path: str = ""
) -> Iterator[tuple[str, ScalarValue]]:
    if not parts:
        if payload is None or isinstance(payload, str | int | float | bool):
            yield path, payload
        return
    part = _PART.fullmatch(parts[0])
    if part is None or not isinstance(payload, dict) or part[1] not in payload:
        return
    value = payload[part[1]]
    field_path = f"{path}.{part[1]}" if path else part[1]
    if part[2] and isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk_leaf(child, parts[1:], f"{field_path}[{index}]")
    elif not part[2]:
        yield from _walk_leaf(value, parts[1:], field_path)


def _unusable_paths(payload: Mapping[str, object]) -> tuple[set[str], bool]:
    observations = payload.get("mcp_semantic_observations")
    if not isinstance(observations, dict):
        return set(), True
    entries = observations.get("unusable_paths")
    paths = (
        {
            item["path"]
            for item in entries
            if isinstance(item, dict) and isinstance(item.get("path"), str)
        }
        if isinstance(entries, list)
        else set()
    )
    return paths, not bool(observations.get("paths_truncated"))


def _item_is_current(meta: Mapping[str, object]) -> bool:
    bounds = observation_bounds(meta)
    return bounds is not None and observation_is_current(*bounds)


def _current_observation_id(
    item_id: str,
    meta: Mapping[str, object],
    account_id: str,
    valid_after: str | None,
    revision: str | None,
    proofs: Mapping[str, object],
) -> str | None:
    """Admit one exact read against both the card metadata and the source sidecar."""
    if not _item_is_current(meta) or (valid_after is not None and revision is None):
        return None
    tool = meta.get("tool_name")
    proof = proofs.get(item_id)
    if not isinstance(tool, str) or not isinstance(proof, dict):
        return None
    if not read_proof_matches(proof, account_id, revision, source_tool=tool):
        return None
    identity = proof.get("observation_id")
    return identity if isinstance(identity, str) else None


def _observe_output(
    item_id: str,
    payload: Mapping[str, object],
    parts: tuple[str, ...],
    relation: RelationPath,
    account_id: str,
    current: bool,
    observation_id: str | None,
    subject: str | None,
) -> Iterator[SemanticValueBinding]:
    """Observe one grounded card field: its value, under the relation the ontology gives it."""
    invalid, complete = _unusable_paths(payload)
    for path, value in _walk_leaf(payload, parts):
        yield source_observation(
            source_ref=f"$registry.{item_id}.{path}",
            source_path=path,
            value=value,
            present=True,
            semantic_type=relation.value_type,
            account_id=account_id,
            entity_type=relation.entity,
            entity_ref=item_id,
            predicate=relation.predicate,
            unusable_paths=invalid,
            observations_complete=complete and current,
            observation_id=observation_id,
            subject=subject,
        )


def registry_source_observations(
    registry: Mapping[str, object],
    account_id: str,
    *,
    valid_after: str | None = None,
    revision: str | None = None,
    proofs: Mapping[str, object] | None = None,
) -> dict[str, SemanticValueBinding]:
    """Read actual server-owned payloads only under the current account scope.

    A field is observed when the ontology relates its card's entity to its declared
    type (ADR-335 amendment 2026-12-06) and some offered role-bearing parameter
    accepts that type — nothing else could ever be bound, and an observation nobody
    can consume would only grow the state. Missing fields produce no observation;
    an expired or incomplete observation is retained as declared evidence, which
    cannot justify a guard exemption. Provider labels and a planner-supplied source
    reference never create facts.
    """
    if not account_id:
        return {}
    consumable = role_value_types(available_manifests())
    if not consumable:
        return {}
    ontology = loaded_ontology()
    observed: dict[str, SemanticValueBinding] = {}
    for item_id, value in registry.items():
        card = _readable_card(item_id, value)
        if card is None:
            continue
        payload, meta, manifest, kind = card
        observation_id = _current_observation_id(
            item_id, meta, account_id, valid_after, revision, proofs or {}
        )
        declared = CARD_ENTITIES.get(kind)
        subject = declared.subject if declared is not None else None
        for parts, relation in _grounded_fields(manifest, kind, consumable, ontology):
            for observation in _observe_output(
                item_id,
                payload,
                parts,
                relation,
                account_id,
                observation_id is not None,
                observation_id,
                subject,
            ):
                observed[observation.source_ref] = observation
    return observed


def _readable_card(
    item_id: str, value: object
) -> tuple[Mapping[str, object], Mapping[str, object], ToolManifest, RegistryItemType] | None:
    """A card the server filed under its own id, by an offered tool, of a known kind."""
    item = _item_dict(value)
    payload, meta = item.get("payload"), item.get("meta")
    if not isinstance(payload, dict) or not isinstance(meta, dict):
        return None
    tool_name, kind = meta.get("tool_name"), card_kind(item.get("type"))
    manifest = available_manifest(tool_name) if isinstance(tool_name, str) else None
    if manifest is None or kind is None or item.get("id") != item_id:
        return None
    return payload, meta, manifest, kind


def _grounded_fields(
    manifest: ToolManifest,
    kind: RegistryItemType,
    consumable: frozenset[str],
    ontology: TypeRegistry,
) -> Iterator[tuple[tuple[str, ...], RelationPath]]:
    """The fields of a ``kind`` card some consumer could take, under their ontology relation."""
    for output in manifest.outputs:
        located = card_field_path(output)
        if located is None or located[0] is not kind or output.semantic_type not in consumable:
            continue
        relation = output_relation(output, ontology)
        if relation is not None:
            yield located[1], relation


def bind_observed_arguments(
    manifest: ToolManifest,
    arguments: Mapping[str, object],
    sources: Mapping[str, SemanticValueBinding],
    *,
    account_id: str,
    selected_sources: Mapping[str, str] | None = None,
) -> tuple[SemanticValueBinding, ...]:
    """Bind only an explicitly selected canonical source, never mere value equality.

    ``selected_sources`` comes from actual reference resolution. A Place Nancy
    merely present in the registry cannot satisfy a request about a person.
    """
    bindings: list[SemanticValueBinding] = []
    for item in semantic_argument_values(manifest, arguments):
        path, value, parameter = item.path, item.value, item.parameter
        if parameter.semantic_role is None or not parameter.semantic_type:
            continue
        selected = (selected_sources or {}).get(path)
        if selected is None:
            continue
        candidates = [
            observed
            for observed in sources.values()
            if observed.source_ref == selected
            and _candidate_matches(observed, account_id, value)
            and binding_satisfies_consumer(
                observed, parameter.semantic_type, parameter.semantic_role
            )
        ]
        if len(candidates) == 1:
            bindings.append(candidates[0].model_copy(update={"path": path}))
    return tuple(bindings)


def _candidate_matches(observed: SemanticValueBinding, account_id: str, value: ScalarValue) -> bool:
    return (
        observed.status == "present"
        and observed.account_id == account_id
        and type(observed.value) is type(value)
        and observed.value == value
        and bool(observed.entity_ref)
    )


def _role_selections(
    manifest: ToolManifest,
    arguments: Mapping[str, object],
    selected: Mapping[str, str],
) -> dict[str, str]:
    """Only declared native situated roles impose a proof obligation on their consumer.

    A selection that resolved to nothing stays selected: the guard judges it
    (``empty_source``) instead of the tool receiving an unread ``None``.
    """
    if manifest.mcp_origin is not None:
        return {}
    return {
        item.path: selected[item.path]
        for item in semantic_argument_values(manifest, arguments, include_null=True)
        if item.path in selected and item.parameter.semantic_role is not None
    }


def config_with_registry_bindings(
    config: RunnableConfig,
    registry: Mapping[str, object],
    tool_name: str,
    arguments: Mapping[str, object],
    *,
    selected_sources: Mapping[str, str] | None = None,
) -> RunnableConfig:
    """Build runtime proof immediately before the guard, never mutate args or registry."""
    _, account, checkpointed = binding_scope_from_config(config)
    manifest = available_manifest(tool_name)
    if account is None or manifest is None:
        return config
    configurable = dict(config.get("configurable") or {})
    valid_after = effective_source_cutoff(config)
    revision = effective_source_revision(config)
    proofs = effective_registry_proofs(config)
    configurable[SEMANTIC_SOURCE_REVISION_KEY] = revision
    configurable[SEMANTIC_REGISTRY_PROOFS_KEY] = proofs
    if valid_after is not None:
        configurable[SEMANTIC_SOURCE_VALID_AFTER_KEY] = valid_after
    sources = {
        **(checkpointed if valid_after is None and revision is None else {}),
        **registry_source_observations(
            registry,
            account,
            valid_after=valid_after,
            revision=revision,
            proofs=proofs,
        ),
    }
    bindings = bind_observed_arguments(
        manifest, arguments, sources, account_id=account, selected_sources=selected_sources
    )
    configurable[SEMANTIC_SOURCE_OBSERVATIONS_KEY] = {
        ref: observed.model_dump(mode="json") for ref, observed in sources.items()
    }
    configurable[SEMANTIC_VALUE_BINDINGS_KEY] = [
        value.model_dump(mode="json") for value in bindings
    ]
    configurable[SEMANTIC_SELECTED_SOURCES_KEY] = _role_selections(
        manifest, arguments, selected_sources or {}
    )
    return {**config, "configurable": configurable}
