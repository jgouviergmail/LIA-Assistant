"""Published Drive selectors and spreadsheet cells fit the real native callables."""

import pytest
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ValidationError

from src.domains.agents.drive.catalogue_manifests import (
    get_files_catalogue_manifest,
    write_spreadsheet_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.schema_admission import admission_errors
from src.domains.agents.tools.drive_tools import get_files_tool
from src.domains.agents.tools.workspace_docs_tools import write_spreadsheet_tool

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "manifest,name,value,accepted",
    [
        (get_files_catalogue_manifest, "file_ids", ["one", "two"], True),
        (get_files_catalogue_manifest, "file_ids", [False], False),
        (write_spreadsheet_catalogue_manifest, "values", [["one", "two"]], True),
        (write_spreadsheet_catalogue_manifest, "values", ["one"], False),
        (write_spreadsheet_catalogue_manifest, "values", [[False]], False),
    ],
)
def test_advertised_array_members_match_the_callable(
    manifest: ToolManifest, name: str, value: object, accepted: bool
) -> None:
    parameter = next(item for item in manifest.parameters if item.name == name)
    advertised = parameter.schema or {"type": parameter.type}
    tool = get_files_tool if name == "file_ids" else write_spreadsheet_tool
    assert isinstance(tool, BaseTool)
    model = tool.tool_call_schema
    assert isinstance(model, type) and issubclass(model, BaseModel)
    public = model.model_json_schema()["properties"][name]
    assert not admission_errors(advertised, public)
    arguments = {name: value, "file_id": "sheet"}
    if accepted:
        assert getattr(model.model_validate(arguments), name) == value
    else:
        with pytest.raises(ValidationError):
            model.model_validate(arguments)


@pytest.mark.parametrize(
    "manifest,name",
    [
        (get_files_catalogue_manifest, "file_ids"),
        (write_spreadsheet_catalogue_manifest, "values"),
    ],
)
def test_untyped_array_would_admit_values_the_callable_refuses(
    manifest: ToolManifest,
    name: str,
) -> None:
    parameter = next(item for item in manifest.parameters if item.name == name)
    assert parameter.schema is not None
    assert admission_errors({"type": "array"}, parameter.schema)
