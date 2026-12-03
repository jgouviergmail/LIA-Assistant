"""A place the batch could not read is named by its failure's kind, never by its words.

A provider's error text can quote the request: an address, a key's project, a query
(ADR-317). The batch kept it twice: in a WARNING log line and in the tool's output.
"""

import json
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from structlog.testing import capture_logs

from src.domains.agents.tools import location_resolution, runtime_helpers
from src.domains.agents.tools.places_tools import GetPlaceDetailsTool

pytestmark = pytest.mark.unit

USER = UUID("00000000-0000-4000-8000-000000000001")
SECRET = "quota of project p-123 exceeded for 12 rue de Metz"


async def test_a_failed_place_is_named_by_kind_never_by_the_providers_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime_helpers, "get_user_language_safe", AsyncMock(return_value="en"))
    monkeypatch.setattr(
        location_resolution, "resolve_implicit_location", AsyncMock(return_value=None)
    )
    place = {
        "id": "kept",
        "displayName": {"text": "Kept"},
        "formattedAddress": "Nancy",
        "location": {"latitude": 48.7, "longitude": 6.2},
    }
    client = MagicMock()
    client.get_place_details = AsyncMock(side_effect=[place, RuntimeError(SECRET)])
    tool = GetPlaceDetailsTool()

    with capture_logs() as logs:
        result = await tool._execute_batch(client, USER, ["kept", "broken"], False)
    output = tool.format_registry_response(result)

    assert [details["id"] for details in result["data"]] == ["kept"]
    assert result["errors"] == [{"place_id": "broken", "error_type": "RuntimeError"}]
    assert output.metadata["errors"] == result["errors"]
    assert SECRET not in json.dumps(result, default=str)
    assert SECRET not in output.model_dump_json()
    assert SECRET not in json.dumps(logs, default=str)
