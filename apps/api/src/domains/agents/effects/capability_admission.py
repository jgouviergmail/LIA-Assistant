"""Native capability authority at invocation and its safe tool/draft dispositions."""

from collections.abc import Awaitable, Callable
from functools import wraps

from src.core.field_names import FIELD_ERROR_CODE, FIELD_SUCCESS
from src.domains.agents.registry import get_global_registry
from src.domains.agents.registry.catalogue import ToolManifestNotFound
from src.domains.agents.tools.common import ToolErrorCode, ToolErrorModel
from src.domains.feature_switches.admission import require_capabilities_fresh_owned
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.registry import capabilities_for_tool


async def admit_native_tool(tool_name: str) -> dict[str, int]:
    """Recheck the registered native's owners without rebuilding its turn catalogue.

    Draft executors retain their own service authority; their ledger name is not
    a manifest. MCP continues through its existing server/account policy.

    Args:
        tool_name: Canonical name of the registered invocation.

    Raises:
        CapabilityAdmissionError: A required capability is disabled or unreadable.
    """
    try:
        manifest = get_global_registry().get_tool_manifest(tool_name)
    except ToolManifestNotFound:
        return {}
    if manifest.mcp_origin is not None:
        return {}
    return await require_capabilities_fresh_owned(
        capabilities_for_tool(manifest.name, manifest.agent, manifest.binding_unit)
    )


def _refusal_code(error: CapabilityAdmissionError) -> ToolErrorCode:
    """One failure vocabulary for direct tools, confirmed tools and native drafts."""
    return (
        ToolErrorCode.CAPABILITY_DISABLED
        if error.reason == "CAPABILITY_DISABLED"
        else ToolErrorCode.DEPENDENCY_ERROR
    )


def draft_admission_failure(error: CapabilityAdmissionError) -> dict[str, object]:
    """Project a typed refusal to card facts, containing no exception text.

    Args:
        error: Fresh capability authority's refusal.

    Returns:
        An explicit failure carrying the canonical, translated code.
    """
    return {
        FIELD_SUCCESS: False,
        FIELD_ERROR_CODE: _refusal_code(error).value,
    }


def refusal_safe[**P, T](
    tool_name: str, call: Callable[P, Awaitable[T]]
) -> Callable[P, Awaitable[T | dict[str, object]]]:
    """Adapt typed admission failures only, after the effect gate closes its books.

    Args:
        tool_name: Canonical name for the refusal context.
        call: Gate which owns claim settlement and consultation recording.

    Returns:
        A tool boundary preserving other results and exceptions unchanged.
    """

    @wraps(call)
    async def invoke(*args: P.args, **kwargs: P.kwargs) -> T | dict[str, object]:
        try:
            return await call(*args, **kwargs)
        except CapabilityAdmissionError as error:
            return ToolErrorModel(
                code=_refusal_code(error),
                message=error.reason,
                context={"tool": tool_name, "reason": error.reason},
                recoverable=error.reason != "CAPABILITY_DISABLED",
            ).to_response()

    return invoke
