"""The location tool uses the common position cascade and identifies its source."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, create_autospec, patch
from uuid import UUID

import pytest

from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
from src.domains.agents.orchestration.parallel_executor import StepResult, _merge_single_step_result
from src.domains.agents.orchestration.plan_schemas import StepType
from src.domains.agents.orchestration.step_results import project_tool_result
from src.domains.agents.places.catalogue_manifests import get_current_location_catalogue_manifest
from src.domains.agents.tools.location_resolution import ResolvedLocation
from src.domains.agents.tools.places_tools import GetCurrentLocationTool
from src.domains.connectors.clients.google_places_client import GooglePlacesClient
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit

_USER_ID = UUID("00000000-0000-4000-8000-000000000001")
_AS_OF = datetime(2026, 11, 20, 12, tzinfo=UTC)
_HOME = ResolvedLocation(lat=40.4, lon=-3.7, source="home", address="Example home")
_LAST_KNOWN = ResolvedLocation(lat=41.4, lon=2.2, source="last_known", as_of=_AS_OF)
_PREFIX = "src.domains.agents.tools.location_resolution"


@pytest.mark.parametrize(
    ("browser", "last_known", "home", "expected_coordinates", "expected_source"),
    [
        ({"lat": 43.3, "lon": 5.4}, _LAST_KNOWN, _HOME, (43.3, 5.4), "browser_geolocation"),
        (None, _LAST_KNOWN, _HOME, (41.4, 2.2), "last_known_location"),
        (None, None, _HOME, (40.4, -3.7), "home_location"),
        (None, None, None, None, None),
    ],
    ids=["browser", "fresh_last_known", "configured_home", "no_source"],
)
async def test_location_tool_uses_the_shared_cascade(
    browser: dict[str, float] | None,
    last_known: ResolvedLocation | None,
    home: ResolvedLocation | None,
    expected_coordinates: tuple[float, float] | None,
    expected_source: str | None,
) -> None:
    """A configured home succeeds when neither live nor fresh stored position exists."""
    tool = GetCurrentLocationTool()
    client: GooglePlacesClient = create_autospec(GooglePlacesClient, instance=True)
    tool.runtime = make_tool_runtime(
        user_id=_USER_ID, language="en", browser_context={"geolocation": browser}
    )
    try:
        with (
            patch(
                "src.domains.agents.tools.runtime_helpers.get_user_language_safe",
                new=AsyncMock(return_value="en"),
            ),
            patch(
                f"{_PREFIX}.get_user_last_known_location", new=AsyncMock(return_value=last_known)
            ),
            patch(f"{_PREFIX}.get_user_home_location", new=AsyncMock(return_value=home)),
            patch.object(
                client,
                "reverse_geocode",
                new=AsyncMock(
                    return_value={
                        "success": True,
                        "formatted_address": "Example address",
                        "locality": "Example City",
                        "country": "Example Country",
                    }
                ),
            ),
            patch(
                "src.domains.connectors.street_view.street_view_thumbnail_url",
                new=AsyncMock(return_value=None),
            ),
        ):
            result = await tool.execute_api_call(client, _USER_ID)
            output = tool.format_registry_response(result)
    finally:
        tool.runtime = None

    if expected_coordinates is None:
        assert result["success"] is False
        assert result["error"] == "geolocation_unavailable"
        assert output.success is False
        assert not output.registry_updates
        return

    assert result["success"] is True
    assert result["data"]["location"] == {
        "lat": expected_coordinates[0],
        "lon": expected_coordinates[1],
    }
    assert result["data"]["source"] == expected_source
    assert output.success is True
    assert output.metadata["source"] == expected_source
    assert len(output.registry_updates) == 1
    item = next(iter(output.registry_updates.values()))
    assert (item.payload["latitude"], item.payload["longitude"]) == expected_coordinates
    projected = project_tool_result(
        output,
        tool_name="get_current_location_tool",
        step_id="step_1",
        turn_id=1,
        correlation_parent_id=None,
        manifest=get_current_location_catalogue_manifest,
        data_share=1,
    )
    completed: dict[str, dict[str, object]] = {}
    _merge_single_step_result(
        completed,
        StepResult(
            step_id="step_1", step_type=StepType.TOOL, success=True, result=projected.result
        ),
    )
    assert (
        ReferenceResolver().resolve("$steps.step_1.locations[0].locality", completed)
        == "Example City"
    )
    if expected_source == "home_location":
        assert "home" in output.message
        assert "last known" not in output.message
        assert result["data"]["as_of"] is None
    elif expected_source == "last_known_location":
        assert _AS_OF.isoformat() in output.message
