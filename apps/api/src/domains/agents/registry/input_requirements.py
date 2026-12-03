"""One required-input registry for final validation and semantic source paths."""

from collections.abc import Collection, Mapping

from src.domains.agents.places.input_contract import PLACES_INPUT_ALTERNATIVES
from src.domains.agents.registry.input_contracts import InputAlternative, is_param_empty

#: A list is one conjunction; a tuple of alternatives is a disjunction of conjunctions.
REQUIRED_PARAMS_BY_TOOL: dict[str, list[str] | tuple[InputAlternative, ...]] = {
    # Gmail tools (v2.0 unified)
    "get_emails_tool": [],  # Unified: query or message_id(s) - all optional
    "send_email_tool": ["to"],  # subject/body optional when content_instruction provided
    # Contacts tools (v2.0 unified)
    "get_contacts_tool": [],  # Unified: query or resource_name(s) - all optional
    # Calendar tools (v2.0 unified)
    "get_events_tool": [],  # Unified: query or event_id(s) - all optional
    "list_calendars_tool": [],  # Container metadata - all optional
    "create_event_tool": ["summary", "start_datetime", "end_datetime"],
    "update_event_tool": ["event_id"],
    "delete_event_tool": ["event_id"],
    # Drive tools (v2.0 unified)
    "get_files_tool": [],  # Unified: query or file_id(s) - all optional
    # Tasks tools (v2.0 unified)
    "get_tasks_tool": [],  # Unified: task_id(s) or filter - all optional
    "list_task_lists_tool": [],  # Container metadata - all optional
    "create_task_tool": ["title"],
    "complete_task_tool": ["task_id"],
    "rename_task_list_tool": ["task_list_id", "title"],
    "move_task_tool": ["task_id", "task_list_id", "destination_list_id"],
    # Weather tools - location is optional (auto-detection via geolocation/home)
    "get_current_weather_tool": [],
    "get_weather_forecast_tool": [],
    "get_hourly_forecast_tool": [],
    # Wikipedia tools
    "search_wikipedia_tool": ["query"],
    "get_wikipedia_summary_tool": ["title"],
    "get_wikipedia_article_tool": ["title"],
    "get_wikipedia_related_tool": ["title"],
    # Context tools
    "resolve_reference_tool": [],
    "get_context_list_tool": [],
    "set_current_item_tool": [],
    "get_context_state_tool": [],
    "list_active_domains_tool": [],
    # INTELLIA LocalQueryEngine
    "local_query_engine_tool": ["query"],
    # Perplexity tools
    "perplexity_search_tool": ["query"],
    "perplexity_ask_tool": ["question"],
    # Places tools (v2.0 unified)
    "get_places_tool": PLACES_INPUT_ALTERNATIVES,
}


def input_alternatives_for(tool_name: str) -> tuple[InputAlternative, ...]:
    """Read the AND/OR declaration through one typed representation."""
    configured = REQUIRED_PARAMS_BY_TOOL.get(tool_name, [])
    if isinstance(configured, tuple):
        return configured
    return (InputAlternative(tuple(configured)),) if configured else ()


def validate_required_params(
    tool_name: str, resolved_args: Mapping[str, object]
) -> tuple[bool, str | None]:
    """Validate public criteria after templates; the tool resolves its context.

    Context such as an opted-in current position is unavailable to this synchronous
    validator. Its absence is neither assumed nor refused: the published contract
    names it, source discovery keeps it conditional and the wrapper resolves it.
    """
    alternatives = input_alternatives_for(tool_name)
    supplied = {name for name, value in resolved_args.items() if not is_param_empty(value)}
    if not alternatives or any(set(option.parameters) <= supplied for option in alternatives):
        return True, None
    if len(alternatives) == 1:
        missing = next(name for name in alternatives[0].parameters if name not in supplied)
        return False, f"Required parameter '{missing}' is empty after template evaluation."
    names = [list(option.parameters) for option in alternatives]
    return False, f"At least one input alternative {names} must be provided for '{tool_name}'."


def get_jinja_required_params(tool_name: str) -> list[str]:
    """Only an unconditional conjunction can be validated template by template."""
    alternatives = input_alternatives_for(tool_name)
    return list(alternatives[0].parameters) if len(alternatives) == 1 else []


def input_requirement_metadata(tool_name: str) -> dict[str, object]:
    """Publish conditional input routes, without repeating ordinary required flags."""
    alternatives = input_alternatives_for(tool_name)
    if len(alternatives) <= 1 and not any(option.context for option in alternatives):
        return {}
    return {"input_alternatives": [option.to_dict() for option in alternatives]}


def assert_input_alternatives_exist(tool_name: str, parameters: Collection[str]) -> None:
    """Reject stale declared routes against their owner's actual public schema."""
    alternatives = input_alternatives_for(tool_name)
    if len(set(alternatives)) != len(alternatives):
        raise AssertionError(f"{tool_name}: duplicate input alternatives")
    declared = {name for option in alternatives for name in option.parameters}
    if unknown := declared - set(parameters):
        raise AssertionError(f"{tool_name}: unknown input parameters {sorted(unknown)}")
