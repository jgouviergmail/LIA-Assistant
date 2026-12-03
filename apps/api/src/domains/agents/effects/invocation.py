"""The actual tool invocation checks graph authority before activity and provider work."""

from collections.abc import Awaitable, Callable

from src.domains.agents.effects.capability_admission import admit_native_tool
from src.domains.agents.expressivity.activity import observe_activity
from src.domains.agents.semantic.plan_proof_scope import active_proof_config, effect_proof_scope
from src.domains.agents.semantic.source_freshness import require_current_sources
from src.infrastructure.streaming.run_admission import authorize_external_work


async def invoke_authorized[T](
    tool_name: str, policy: str | None, act: Callable[[], Awaitable[T]]
) -> T:
    """Preserve result/exception identity and the caller's existing effect claim."""
    await authorize_external_work()
    revisions = await admit_native_tool(tool_name)
    config = active_proof_config()
    if config is not None:
        await require_current_sources(tool_name, config)
    with effect_proof_scope(tool_name, policy, capability_revisions=revisions):
        return await observe_activity(tool_name, policy, act)
