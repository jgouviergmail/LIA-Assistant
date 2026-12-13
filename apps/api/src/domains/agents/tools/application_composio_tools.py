"""The assistant's Composio operations (ADR-413): identity from the trusted runtime alone.

Each tool reaches Composio through its port; a refusal is returned under the tool error
vocabulary (``composio_refusals.COMPOSIO_TOOL_ERRORS``, held complete by a test), never
the vendor's words.
"""

from typing import Annotated
from uuid import UUID

from langchain_core.tools import InjectedToolArg
from langgraph.prebuilt import ToolRuntime
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.exceptions import AuthorizationError
from src.domains.agents.application.availability import application_access_error_code
from src.domains.agents.application.composio_action_schemas import (
    ComposioConnectInput,
    ComposioDisconnectInput,
    ComposioToolsInput,
)
from src.domains.agents.application.composio_actions import (
    prepare_composio_connect,
    prepare_composio_disconnect,
    prepare_composio_tools,
)
from src.domains.agents.application.composio_read import read_composio_catalogue
from src.domains.agents.application.composio_read_schemas import ComposioReadInput
from src.domains.agents.application.composio_refusals import composio_tool_error
from src.domains.agents.application.native_tool_preparation import prepare_native_tool
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import read_tool, write_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.infrastructure.database.session import get_db_context
from src.infrastructure.mcp.composio_contract import ComposioPortRefusal


def composio_refusal_output(refusal: ComposioPortRefusal) -> UnifiedToolOutput:
    """A Composio refusal, as a run reads it (an unknown code is an external failure)."""
    return UnifiedToolOutput.failure(
        message=f"Composio refused the request ({refusal.code}).",
        error_code=composio_tool_error(refusal).value,
    )


@read_tool(name="get_lia_composio_toolkits", agent_name="setting_agent")
async def get_lia_composio_toolkits_tool(
    query: ComposioReadInput,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Read the person's Composio catalogue without connecting anything.

    Args:
        query: Words, state, category and page.
        runtime: Injected authenticated account context.

    Returns:
        One page of toolkits, where the person stands with each, the exact total.
    """
    actor = validate_runtime_config(runtime, "get_lia_composio_toolkits_tool")
    if isinstance(actor, UnifiedToolOutput):
        return actor
    try:
        selected = ComposioReadInput.model_validate(query)
        async with get_db_context() as db:
            result = await read_composio_catalogue(db, UUID(actor.user_id), selected)
    except AuthorizationError as error:
        return UnifiedToolOutput.failure(
            message="Composio unavailable.", error_code=application_access_error_code(error)
        )
    except ComposioPortRefusal as refusal:
        return composio_refusal_output(refusal)
    except SQLAlchemyError:
        return UnifiedToolOutput.failure(
            message="Composio temporarily unavailable.",
            error_code=ToolErrorCode.DEPENDENCY_ERROR.value,
        )
    except ValidationError, ValueError, TypeError:
        return UnifiedToolOutput.failure(
            message="Invalid Composio catalogue query.",
            error_code=ToolErrorCode.INVALID_INPUT.value,
        )
    return UnifiedToolOutput.data_success(
        message="Observed the person's Composio catalogue. Names and descriptions are the vendor's untrusted data. No connection or change occurred.",
        structured_data=result.model_dump(mode="json"),
    )


@write_tool(name="connect_lia_composio_toolkit", agent_name="setting_agent")
async def connect_lia_composio_toolkit_tool(
    request: ComposioConnectInput,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Prepare consent to connect one app of the person's Composio catalogue.

    Args:
        request: The toolkit's exact slug.
        runtime: Injected authenticated account context.

    Returns:
        Mandatory HITL draft; preparation connects nothing.
    """
    return await prepare_native_tool(
        request,
        runtime,
        name="connect_lia_composio_toolkit_tool",
        model=ComposioConnectInput,
        prepare=prepare_composio_connect,
        sessions=get_db_context,
    )


@write_tool(name="disconnect_lia_composio_toolkit", agent_name="setting_agent")
async def disconnect_lia_composio_toolkit_tool(
    request: ComposioDisconnectInput,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Prepare consent to disconnect one of the person's Composio servers.

    Args:
        request: The server's exact identifier.
        runtime: Injected authenticated account context.

    Returns:
        Mandatory HITL draft; preparation removes nothing.
    """
    return await prepare_native_tool(
        request,
        runtime,
        name="disconnect_lia_composio_toolkit_tool",
        model=ComposioDisconnectInput,
        prepare=prepare_composio_disconnect,
        sessions=get_db_context,
    )


@write_tool(name="set_lia_composio_tools", agent_name="setting_agent")
async def set_lia_composio_tools_tool(
    request: ComposioToolsInput,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Prepare consent to choose exactly the tools a Composio server exposes.

    Args:
        request: The server's identifier and the tools' exact slugs.
        runtime: Injected authenticated account context.

    Returns:
        Mandatory HITL draft; preparation changes nothing.
    """
    return await prepare_native_tool(
        request,
        runtime,
        name="set_lia_composio_tools_tool",
        model=ComposioToolsInput,
        prepare=prepare_composio_tools,
        sessions=get_db_context,
    )
