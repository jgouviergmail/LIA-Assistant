"""Unified wrappers keep their implemented branches when obsolete entry points retire."""

from types import ModuleType
from unittest.mock import AsyncMock

import pytest
from langchain_core.tools import StructuredTool

from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.tools import drive_tools, google_contacts_tools, tasks_tools
from src.domains.agents.tools.output import UnifiedToolOutput
from tests.helpers.runtime_context import installed_runtime_context, make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "module,name,branch,arguments,mode",
    [
        (
            google_contacts_tools,
            "get_contacts_tool",
            "_search_contacts_tool_instance",
            {"query": "Ada", "fields": ["names"], "force_refresh": True},
            ContextSaveMode.LIST,
        ),
        (
            google_contacts_tools,
            "get_contacts_tool",
            "_list_contacts_tool_instance",
            {"max_results": 4},
            ContextSaveMode.LIST,
        ),
        (
            google_contacts_tools,
            "get_contacts_tool",
            "_get_contact_details_tool_instance",
            {"resource_name": "people/one", "query": "ignored"},
            ContextSaveMode.CURRENT,
        ),
        (
            google_contacts_tools,
            "get_contacts_tool",
            "_get_contact_details_tool_instance",
            {"resource_names": ["people/one", "people/two"]},
            ContextSaveMode.CURRENT,
        ),
        (
            drive_tools,
            "get_files_tool",
            "_search_files_tool_instance",
            {"query": "budget", "search_mode": "full_text", "force_refresh": True},
            None,
        ),
        (
            drive_tools,
            "get_files_tool",
            "_search_files_tool_instance",
            {"mime_type": "application/pdf"},
            None,
        ),
        (
            drive_tools,
            "get_files_tool",
            "_list_files_tool_instance",
            {"folder_id": "folder-one", "content_type": "folders_only"},
            None,
        ),
        (
            drive_tools,
            "get_files_tool",
            "_get_file_details_tool_instance",
            {"file_id": "one", "include_content": True, "query": "ignored"},
            None,
        ),
        (
            drive_tools,
            "get_files_tool",
            "_get_file_details_tool_instance",
            {"file_ids": ["one", "two"]},
            None,
        ),
        (
            tasks_tools,
            "get_tasks_tool",
            "_list_tasks_tool_instance",
            {"task_list_id": "list-one", "only_completed": True},
            ContextSaveMode.LIST,
        ),
        (
            tasks_tools,
            "get_tasks_tool",
            "_get_task_details_tool_instance",
            {"task_id": "one", "task_list_id": "list-one"},
            ContextSaveMode.CURRENT,
        ),
        (
            tasks_tools,
            "get_tasks_tool",
            "_get_task_details_tool_instance",
            {"task_ids": ["one", "two"]},
            ContextSaveMode.CURRENT,
        ),
    ],
)
async def test_public_reader_reaches_the_right_implementation_and_keeps_its_output(
    module: ModuleType,
    name: str,
    branch: str,
    arguments: dict[str, object],
    mode: ContextSaveMode | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = UnifiedToolOutput.data_success(
        message="Synthetic read", structured_data={"ids": ["one", "two"], "truncated": True}
    )
    called = AsyncMock(return_value=output)
    monkeypatch.setattr(getattr(module, branch), "execute", called)
    tool = getattr(module, name)
    assert isinstance(tool, StructuredTool)
    runtime = make_tool_runtime()
    supplied = dict(arguments)
    supplied["runtime"] = runtime
    with installed_runtime_context(runtime.context):
        result = await tool.ainvoke(supplied)
    assert result is output
    assert result.context_save_mode == mode
    assert result.structured_data == {"ids": ["one", "two"], "truncated": True}
    called.assert_awaited_once()
    assert called.call_args.kwargs["runtime"] is runtime
    for key, value in arguments.items():
        if value == "ignored":
            assert key not in called.call_args.kwargs
        else:
            target = "limit" if module is google_contacts_tools and key == "max_results" else key
            assert called.call_args.kwargs[target] == value


@pytest.mark.parametrize(
    "module,retired",
    [
        (
            google_contacts_tools,
            {"search_contacts_tool", "list_contacts_tool", "get_contact_details_tool"},
        ),
        (drive_tools, {"search_files_tool", "list_files_tool", "get_file_details_tool"}),
        (tasks_tools, {"list_tasks_tool", "get_task_details_tool"}),
    ],
)
def test_obsolete_native_readers_cannot_be_discovered_as_public_tools(
    module: ModuleType, retired: set[str]
) -> None:
    # The registry walks module attributes, not __all__: removing an export is insufficient.
    public = {name for name, value in vars(module).items() if isinstance(value, StructuredTool)}
    assert not public & retired
