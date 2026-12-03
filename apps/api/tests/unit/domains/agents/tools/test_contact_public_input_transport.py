"""Published contact projections and refresh flags reach every unified read mode."""

import inspect
from unittest.mock import AsyncMock

import pytest
from langchain_core.tools import StructuredTool

from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.registry.semantic_callable_inventory import inspect_native_callable
from src.domains.agents.tools import google_contacts_tools as contacts
from src.domains.agents.tools.output import UnifiedToolOutput
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("arguments", "instance_name"),
    [
        ({}, "_list_contacts_tool_instance"),
        ({"query": "name"}, "_search_contacts_tool_instance"),
        ({"resource_name": "people/one"}, "_get_contact_details_tool_instance"),
        ({"resource_names": ["people/one", "people/two"]}, "_get_contact_details_tool_instance"),
    ],
)
@pytest.mark.parametrize("force_refresh", [False, True])
async def test_public_options_reach_the_selected_contact_reader(
    monkeypatch: pytest.MonkeyPatch,
    arguments: dict[str, object],
    instance_name: str,
    force_refresh: bool,
) -> None:
    published = {field.name for field in get_contacts_catalogue_manifest.parameters}
    assert {"fields", "force_refresh"} <= published
    tool: object = contacts.get_contacts_tool
    assert isinstance(tool, StructuredTool)
    inspected = inspect_native_callable(tool)
    assert inspected.public_model is not None
    requested = {**arguments, "fields": ["emailAddresses"], "force_refresh": force_refresh}
    validated = inspected.public_model.model_validate(requested).model_dump(exclude_unset=True)
    output = UnifiedToolOutput.data_success(message="Contact reader answered")
    reader = AsyncMock(return_value=output)
    monkeypatch.setattr(getattr(contacts, instance_name), "execute", reader)
    assert tool.coroutine is not None
    result = await inspect.unwrap(tool.coroutine)(runtime=make_tool_runtime(), **validated)
    assert result is output
    assert reader.await_count == 1
    assert reader.call_args.kwargs["fields"] == requested["fields"]
    assert reader.call_args.kwargs["force_refresh"] is force_refresh
