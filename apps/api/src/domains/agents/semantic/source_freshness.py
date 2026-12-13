"""Selected canonical sources must remain situated until their actual consumer runs."""

from collections.abc import Mapping

from pydantic import ValidationError

from src.domains.agents.registry.value_contracts import (
    SemanticFieldRole,
    accepted_value_types,
)
from src.domains.agents.semantic.argument_values import (
    SemanticArgumentValue,
    semantic_argument_values,
)
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.param_guard import (
    VALUE_KIND_EMPTY_SOURCE,
    VALUE_KIND_UNPROVEN_SOURCE,
    VALUE_KIND_UNRELATED_SOURCE,
    SemanticParamViolation,
)
from src.domains.agents.semantic.proof_state import SemanticReadProof, effective_registry_proofs
from src.domains.agents.semantic.source_accounts import invalid_source_accounts
from src.domains.agents.semantic.value_bindings import (
    SEMANTIC_SELECTED_SOURCES_KEY,
    SEMANTIC_UNADMITTED_SOURCES_KEY,
    BindingScope,
    SemanticValueBinding,
    binding_scope_from_config,
    usable_binding_sources,
    value_binding_exempts_collision,
)
from src.domains.feature_switches.admission import require_capabilities_fresh_owned
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.registry import PlatformCapability, capabilities_for_tool


def _selected_paths(config: Mapping[str, object]) -> dict[str, str]:
    configurable = config.get("configurable")
    values = configurable if isinstance(configurable, dict) else {}
    selected = values.get(SEMANTIC_SELECTED_SOURCES_KEY)
    return (
        {
            path: ref if isinstance(ref, str) else ""
            for path, ref in selected.items()
            if isinstance(path, str)
        }
        if isinstance(selected, dict)
        else {}
    )


def _selected_refs(config: Mapping[str, object], scope: BindingScope) -> set[str]:
    return set(_selected_paths(config).values()) | {binding.source_ref for binding in scope[0]}


def _withdraw_invalid_sources(
    scope: BindingScope,
    expected: Mapping[str, dict[str, int]],
    current: Mapping[str, int],
    invalid: set[str],
) -> BindingScope:
    """Combine authority verdicts with the newly read clock, preserving all records."""
    sources = dict(scope[2])
    for ref, revisions in expected.items():
        if any(current.get(key) != revision for key, revision in revisions.items()):
            invalid.add(ref)
    for ref in invalid:
        sources[ref] = sources[ref].model_copy(update={"status": "declared"})
    return scope[0], scope[1], sources


async def fresh_binding_scope(config: Mapping[str, object], scope: BindingScope) -> BindingScope:
    """Read each selected native source generation once, with no session around a call."""
    proofs = effective_registry_proofs(config)
    expected: dict[str, dict[str, int]] = {}
    required: set[PlatformCapability] = set()
    for ref in _selected_refs(config, scope):
        source = scope[2].get(ref)
        if source is None or source.status != "present":
            continue
        try:
            proof = SemanticReadProof.model_validate(proofs.get(source.entity_ref or ""))
        except ValidationError:
            expected[ref] = {"invalid": -1}
            continue
        manifest = available_manifest(proof.source_tool)
        if manifest is None:
            expected[ref] = {"invalid": -1}
            continue
        if manifest.mcp_origin is not None:
            continue
        owners = capabilities_for_tool(manifest.name, manifest.agent, manifest.binding_unit)
        required.update(owners)
        expected[ref] = proof.capability_revisions
        if set(proof.capability_revisions) != {owner.value for owner in owners}:
            expected[ref] = {"invalid": -1}
    try:
        current = await require_capabilities_fresh_owned(required)
    except CapabilityAdmissionError:
        current = {}
    invalid_accounts = await invalid_source_accounts(_selected_refs(config, scope), proofs, scope)
    # A concurrent effect can advance the clock while this database read awaits.
    return _withdraw_invalid_sources(
        binding_scope_from_config(config), expected, current, invalid_accounts
    )


async def require_current_sources(tool_name: str, config: Mapping[str, object]) -> None:
    """Recheck proven situated bindings at the last door before actual work.

    General identifiers retain the structural admission contract: only the
    explicit role selections and their bindings impose these obligations.
    """
    manifest = available_manifest(tool_name)
    if manifest is not None and manifest.mcp_origin is not None:
        return
    scope = await fresh_binding_scope(config, binding_scope_from_config(config))
    bindings, account, sources = scope
    required = set(_selected_paths(config).items()) | {
        (binding.path, binding.source_ref) for binding in bindings
    }
    usable = {
        (binding.path, binding.source_ref)
        for binding in usable_binding_sources(bindings, account or "", sources)
    }
    if required - usable:
        raise ValueError("Selected source changed or expired. Read it again before retrying.")


def _refusal_kind(
    source_ref: str | None,
    semantic_type: str,
    consumer_role: SemanticFieldRole,
    sources: Mapping[str, SemanticValueBinding],
) -> str:
    """Say WHY a selection is refused: its meaning, or its reading.

    An observation exists only for a field the ontology relates to a type some
    consumer accepts. No observation, or one of a type this consumer refuses, means
    the chained field does not mean what the parameter needs (``unrelated_source``);
    a related field whose reading is stale, foreign or changed is ``unproven_source``.

    Args:
        source_ref: The selected source, or None when the selection names none.
        semantic_type: The consuming parameter's own type.
        consumer_role: The consuming parameter's role.
        sources: The turn's observations, by source reference.

    Returns:
        ``VALUE_KIND_UNRELATED_SOURCE`` or ``VALUE_KIND_UNPROVEN_SOURCE``.
    """
    observed = sources.get(source_ref) if source_ref is not None else None
    if observed is None or observed.semantic_type not in accepted_value_types(
        consumer_role, semantic_type
    ):
        return VALUE_KIND_UNRELATED_SOURCE
    return VALUE_KIND_UNPROVEN_SOURCE


def _is_empty(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _emptiness_is_meant(observed: SemanticValueBinding | None, role: SemanticFieldRole) -> bool:
    """An empty field of a card that IS what the consumer resolves from nothing loses nothing.

    The current-location card always describes the person's own position, and a
    location consumer resolves that same position from an empty value: chaining
    its empty locality leaves the consumer its own fallback, no other subject.

    Args:
        observed: The observation of the selected field, if the turn holds one.
        role: The consuming parameter's role.

    Returns:
        True when the card's subject is what the consumer's empty value means.
    """
    return (
        observed is not None
        and role.empty_means is not None
        and observed.subject == role.empty_means
    )


def _unadmitted_paths(config: Mapping[str, object]) -> frozenset[str]:
    configurable = config.get("configurable")
    paths = (
        configurable.get(SEMANTIC_UNADMITTED_SOURCES_KEY)
        if isinstance(configurable, Mapping)
        else None
    )
    return frozenset(paths) if isinstance(paths, Mapping) else frozenset()


def _within(path: str, roots: frozenset[str]) -> bool:
    """Whether ``path`` is one of ``roots`` or lies under one: a selector (``[*]``)
    resolves a scalar parameter's reference to a list, read at ``location[0]``."""
    return any(path == root or path.startswith((root + "[", root + ".")) for root in roots)


def selected_source_violation(
    tool_name: str,
    arguments: Mapping[str, object],
    config: Mapping[str, object],
    scope: BindingScope,
) -> SemanticParamViolation | None:
    """Refuse an unsupported selection independently of optional name/kind judgments."""
    manifest = available_manifest(tool_name)
    if manifest is None or manifest.mcp_origin is not None:
        return None
    bindings = scope[0]
    selected = _selected_paths(config)
    selected.update(
        {binding.path: binding.source_ref for binding in bindings if binding.path not in selected}
    )
    unadmitted = _unadmitted_paths(config)
    for item in semantic_argument_values(manifest, arguments, include_null=True):
        parameter = item.parameter
        role = parameter.semantic_role
        if not parameter.semantic_type or role is None:
            continue
        if _within(item.path, unadmitted):
            # Read through a path no card selection holds, and meaning nothing the
            # role accepts (site_meaning): refused for its meaning like a selected one.
            return SemanticParamViolation(
                tool_name, item.path, parameter.semantic_type, "", VALUE_KIND_UNRELATED_SOURCE
            )
        if item.path not in selected:
            continue
        kind = _selected_refusal(item, role, selected[item.path] or None, scope)
        if kind is not None:
            value = "" if _is_empty(item.value) else str(item.value)
            return SemanticParamViolation(
                tool_name, item.path, parameter.semantic_type, value, kind
            )
    return None


def _selected_refusal(
    item: SemanticArgumentValue,
    role: SemanticFieldRole,
    source_ref: str | None,
    scope: BindingScope,
) -> str | None:
    """Why one selected value is refused, or None when its source vouches for it.

    Args:
        item: The argument value, at its leaf.
        role: The leaf's role.
        source_ref: The selected source.
        scope: The turn's bindings, account and observations.

    Returns:
        The refusal kind: the meaning first (an empty free label is a wrong field
        before an empty one), then the emptiness, then the reading; None to admit.
    """
    bindings, account, sources = scope
    semantic_type = item.parameter.semantic_type or ""
    kind = _refusal_kind(source_ref, semantic_type, role, sources)
    if _is_empty(item.value):
        if kind == VALUE_KIND_UNRELATED_SOURCE:
            return kind
        meant = _emptiness_is_meant(sources.get(source_ref or ""), role)
        return None if meant else VALUE_KIND_EMPTY_SOURCE
    exempt = value_binding_exempts_collision(
        bindings,
        path=item.path,
        value=item.value,
        semantic_type=semantic_type,
        consumer_role=role,
        account_id=account,
        known_sources=sources,
    )
    return None if exempt else kind
