"""Selected canonical sources must remain situated until their actual consumer runs."""

from collections.abc import Mapping

from pydantic import ValidationError

from src.domains.agents.semantic.argument_values import semantic_argument_values
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.param_guard import SemanticParamViolation
from src.domains.agents.semantic.proof_state import SemanticReadProof, effective_registry_proofs
from src.domains.agents.semantic.source_accounts import invalid_source_accounts
from src.domains.agents.semantic.value_bindings import (
    SEMANTIC_SELECTED_SOURCES_KEY,
    BindingScope,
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
    bindings, account, sources = scope
    paths = set(_selected_paths(config))
    paths.update(binding.path for binding in bindings)
    for item in semantic_argument_values(manifest, arguments):
        parameter = item.parameter
        if item.path not in paths or not parameter.semantic_type or parameter.semantic_role is None:
            continue
        if not value_binding_exempts_collision(
            bindings,
            path=item.path,
            value=item.value,
            semantic_type=parameter.semantic_type,
            expected_role=parameter.semantic_role,
            account_id=account,
            known_sources=sources,
        ):
            return SemanticParamViolation(
                tool_name, item.path, parameter.semantic_type, str(item.value), "unproven_source"
            )
    return None
