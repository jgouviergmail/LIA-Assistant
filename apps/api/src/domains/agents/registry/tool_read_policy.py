"""Declared read eligibility for source discovery, reuse and bounded execution."""

from src.domains.agents.registry.catalogue import (
    POLICY_EXEMPT_CATEGORIES,
    ToolManifest,
    get_tool_category,
    is_read_only_tool,
)


def is_pure_read_tool(manifest: ToolManifest) -> bool:
    """Whether the declared tool can only read, independent of availability.

    Opaque delegation never grants read trust. Only the existing boot-validated
    search exemption permits an absent policy; category alone proves nothing.
    Preparing a draft is not a pure read, but that does not mean it performed
    the future effect. Invocation invalidation is a separate decision.

    Args:
        manifest: The offered contract, not an inferred callable name.

    Returns:
        True for an explicit read or a policy-exempt search without delegation.
    """
    if manifest.delegates_execution or not is_read_only_tool(manifest):
        return False
    if manifest.mutation_policy is not None:
        return manifest.mutation_policy == "read"
    return get_tool_category(manifest) in POLICY_EXEMPT_CATEGORIES
