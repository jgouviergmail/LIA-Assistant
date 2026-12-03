"""Weather alert tools take the account from the trusted runtime, never from the model.

The read returns the settings' overview; the acts prepare exact drafts through the
shared native boundary (`prepare_native_tool`): a rule asks for confirmation, the
reversible preferences apply directly. None reads weather or sends anything.
"""

from typing import Annotated
from uuid import UUID

from langchain_core.tools import InjectedToolArg
from langgraph.prebuilt import ToolRuntime
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.exceptions import AuthorizationError
from src.domains.agents.application.availability import application_access_error_code
from src.domains.agents.application.native_tool_preparation import prepare_native_tool
from src.domains.agents.application.operation_spec import (
    EMPTY_READ_DISPOSITION,
    ApplicationEmptyRead,
)
from src.domains.agents.application.weather_alert_schemas import (
    WeatherAlertPreferencesPatch,
    WeatherAlertRuleConfiguration,
    WeatherAlertRuleDeleteRequest,
    WeatherAlertRuleUpdateRequest,
)
from src.domains.agents.application.weather_alerts import (
    prepare_weather_alert_preferences,
    prepare_weather_alert_rule_creation,
    prepare_weather_alert_rule_removal,
    prepare_weather_alert_rule_update,
    read_weather_alerts,
)
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.decorators import read_tool, write_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.infrastructure.database.session import get_db_context

_Runtime = Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg]


@read_tool(name="get_lia_weather_alerts", agent_name="setting_agent")
async def get_lia_weather_alerts_tool(
    query: Annotated[ApplicationEmptyRead | None, EMPTY_READ_DISPOSITION] = None,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Read the person's weather alert settings without reading any weather.

    Args:
        query: Nothing to choose: the account's own settings overview.
        runtime: Injected authenticated account context.

    Returns:
        The switch, official level, hours, rules, bounds, presets and known places.
    """
    actor = validate_runtime_config(runtime, "get_lia_weather_alerts_tool")
    if isinstance(actor, UnifiedToolOutput):
        return actor
    try:
        ApplicationEmptyRead.model_validate({} if query is None else query)
    except ValidationError:
        return UnifiedToolOutput.failure(message="Invalid request.", error_code="INVALID_INPUT")
    try:
        async with get_db_context() as db:
            overview = await read_weather_alerts(db, UUID(actor.user_id))
    except AuthorizationError as error:
        return UnifiedToolOutput.failure(
            message="Weather alert settings unavailable.",
            error_code=application_access_error_code(error),
        )
    except SQLAlchemyError:
        return UnifiedToolOutput.failure(
            message="Weather alert settings temporarily unavailable.",
            error_code="DEPENDENCY_ERROR",
        )
    except ValueError:
        return UnifiedToolOutput.failure(
            message="Stored weather alert settings invalid.",
            error_code="INVALID_RESPONSE_FORMAT",
        )
    return UnifiedToolOutput.data_success(
        message="Weather alert settings; no weather was read and nothing was sent.",
        structured_data=overview.model_dump(mode="json"),
    )


@write_tool(name="update_lia_weather_alert_preferences", agent_name="setting_agent")
async def update_lia_weather_alert_preferences_tool(
    patch: WeatherAlertPreferencesPatch, runtime: _Runtime = None
) -> UnifiedToolOutput:
    """Save the named weather alert preferences (reversible, applied directly).

    Args:
        patch: Only the preferences to change.
        runtime: Injected authenticated account context.

    Returns:
        The saved state, or why nothing was saved.
    """
    return await prepare_native_tool(
        patch,
        runtime,
        name="update_lia_weather_alert_preferences_tool",
        model=WeatherAlertPreferencesPatch,
        prepare=prepare_weather_alert_preferences,
        sessions=get_db_context,
    )


@write_tool(name="create_lia_weather_alert_rule", agent_name="setting_agent")
async def create_lia_weather_alert_rule_tool(
    configuration: WeatherAlertRuleConfiguration, runtime: _Runtime = None
) -> UnifiedToolOutput:
    """Prepare one weather alert rule for exact approval; nothing is written before it.

    Args:
        configuration: The whole rule, its threshold within the measure's bounds.
        runtime: Injected authenticated account context.

    Returns:
        A pending confirmation of the rule.
    """
    return await prepare_native_tool(
        configuration,
        runtime,
        name="create_lia_weather_alert_rule_tool",
        model=WeatherAlertRuleConfiguration,
        prepare=prepare_weather_alert_rule_creation,
        sessions=get_db_context,
    )


@write_tool(name="update_lia_weather_alert_rule", agent_name="setting_agent")
async def update_lia_weather_alert_rule_tool(
    selection: WeatherAlertRuleUpdateRequest, runtime: _Runtime = None
) -> UnifiedToolOutput:
    """Prepare a change of one owned rule for exact approval, before and after shown.

    Args:
        selection: The owned rule id and only the fields to change.
        runtime: Injected authenticated account context.

    Returns:
        A pending confirmation of the change.
    """
    return await prepare_native_tool(
        selection,
        runtime,
        name="update_lia_weather_alert_rule_tool",
        model=WeatherAlertRuleUpdateRequest,
        prepare=prepare_weather_alert_rule_update,
        sessions=get_db_context,
    )


@write_tool(name="delete_lia_weather_alert_rule", agent_name="setting_agent")
async def delete_lia_weather_alert_rule_tool(
    selection: WeatherAlertRuleDeleteRequest, runtime: _Runtime = None
) -> UnifiedToolOutput:
    """Prepare the deletion of one owned rule for exact approval; its history stays.

    Args:
        selection: The owned rule id.
        runtime: Injected authenticated account context.

    Returns:
        A pending confirmation of the deletion.
    """
    return await prepare_native_tool(
        selection,
        runtime,
        name="delete_lia_weather_alert_rule_tool",
        model=WeatherAlertRuleDeleteRequest,
        prepare=prepare_weather_alert_rule_removal,
        sessions=get_db_context,
    )
