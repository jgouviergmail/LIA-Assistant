"""
LangChain v1 tools for Google Places operations.

LOT 10: Google Places API integration for location search.

Note: Google Places uses global API Key authentication (GOOGLE_API_KEY from settings).
This follows the ConnectorTool pattern with uses_global_api_key=True flag.
Users enable the connector via simple toggle (no OAuth flow required).

API Reference:
- https://developers.google.com/maps/documentation/places/web-service/overview

Features:
- Text search for places
- Nearby search with radius
- Place details retrieval

Data Registry Integration:
    Places results are registered in ContextTypeRegistry to enable:
    - Contextual references ("the restaurant", "that place near me")
    - Data persistence for response_node
    - Cross-domain queries with LocalQueryEngine
"""

from typing import Annotated, Any
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import BaseModel

from src.core.config import get_settings
from src.core.constants import (
    PLACES_DETAIL_LEVEL_FULL,
    PLACES_DETAIL_LEVEL_LITE,
    PLACES_MIN_RATING_MAX,
    PLACES_MIN_RATING_MIN,
    PLACES_VALID_PRICE_LEVELS,
    PlacesDetailLevel,
)
from src.core.i18n import normalize_language
from src.core.i18n_api_messages import APIMessages
from src.domains.agents.constants import (
    AGENT_PLACE,
    CONTEXT_DOMAIN_LOCATION,
    CONTEXT_DOMAIN_PLACES,
)
from src.domains.agents.context.registry import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.data_registry.cache_provenance import any_cached, cache_flag
from src.domains.agents.places.input_contract import location_supplies_query, normalized_criteria
from src.domains.agents.registry.input_requirements import validate_required_params
from src.domains.agents.tools.base import ConnectorTool
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.agents.tools.location_resolution import ResolvedLocation
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.places_environment import (
    apply_street_view_fallback,
    attach_place_air_quality,
)
from src.domains.agents.tools.places_formatting import (
    _format_place,
    format_place_details,
)
from src.domains.agents.tools.validation_helpers import validate_positive_int_or_default
from src.domains.agents.utils.distance import circle_to_viewport
from src.domains.agents.utils.i18n_location import DistanceSource
from src.domains.connectors.clients.google_geocoding_helpers import forward_geocode
from src.domains.connectors.clients.google_places_client import (
    PLACE_DETAILS_FIELDS,
    GooglePlacesClient,
    place_search_fields,
)
from src.domains.connectors.media_attribution import with_attribution
from src.domains.connectors.models import ConnectorType

logger = structlog.get_logger(__name__)

#: The coverage token of a single place's details that measured its air quality:
#: a batch never does, so a later batch of the place keeps that card (ADR-022
#: amendment 2026-12-04).
_COVERAGE_AIR_QUALITY = "airQuality"


# ============================================================================
# DATA REGISTRY INTEGRATION
# ============================================================================


class PlaceItem(BaseModel):
    """Schema for Google Places data in context registry."""

    id: str  # Google Place ID
    name: str  # Place name
    address: str = ""  # Formatted address
    rating: float | None = None  # Rating (1-5)
    types: list[str] = []  # Place types (restaurant, cafe, etc.)
    google_maps_url: str = ""  # Google Maps URL


# Register Places context type for Data Registry support
# This enables contextual references like "the restaurant", "that place"
ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_PLACES,
        agent_name=AGENT_PLACE,
        item_schema=PlaceItem,
        primary_id_field="id",
        display_name_field="name",
        reference_fields=["name", "address", "types"],
        candidate_fields=["name", "address"],
        icon="📍",
    )
)


# ============================================================================
# TOOL 1: UNIFIED SEARCH PLACES (Text Search + Nearby Search combined)
# ============================================================================


class SearchPlacesTool(ToolOutputMixin, ConnectorTool[GooglePlacesClient]):
    """
    Unified search places tool using ConnectorTool architecture with global API Key.

    Combines Text Search and Nearby Search into a single intelligent tool:
    - Text Search: Used when `query` is provided (semantic search)
    - Nearby Search: Used when only `place_type` is provided (proximity search)

    Location resolution is automatic based on:
    - Browser geolocation (if available)
    - Home address from settings (if configured)
    - Explicit coordinates (if provided)

    Benefits:
    - Single tool for all place searches (simpler for planner)
    - Global API Key authentication (no OAuth flow needed)
    - Distributed rate limiting
    - Intelligent location resolution
    """

    connector_type = ConnectorType.GOOGLE_PLACES
    client_class = GooglePlacesClient
    registry_enabled = True  # Enable Data Registry mode
    uses_global_api_key = True  # Uses global GOOGLE_API_KEY instead of OAuth

    def __init__(self) -> None:
        """Initialize search places tool."""
        super().__init__(tool_name="get_places_tool", operation="search")

    async def execute_api_call(
        self,
        client: GooglePlacesClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Execute search places API call - unified business logic.

        Chooses between Text Search and Nearby Search based on parameters:
        - If `query` provided: Use Text Search API with location bias
        - If only `place_type` provided: Use Nearby Search API with center point
        """
        from src.domains.agents.tools.location_resolution import (
            resolve_implicit_location,
            resolve_location,
        )
        from src.domains.agents.tools.runtime_helpers import (
            get_original_user_message,
            get_user_language_safe,
        )

        settings = get_settings()

        # Extract parameters
        query: str = kwargs.get("query", "") or ""
        location: str | None = kwargs.get("location") or None
        place_type: str | None = kwargs.get("place_type") or None

        # Clean location: replace newlines with ", " for Google Places API compatibility
        # Addresses from contacts often have \n for frontend display
        if location:
            location = location.replace("\n", ", ").replace("  ", " ").strip()
        open_now: bool = kwargs.get("open_now", False)
        min_rating: float | None = kwargs.get("min_rating")
        price_levels: list[str] | None = kwargs.get("price_levels")
        force_refresh: bool = kwargs.get("force_refresh", False)
        # "lite" keeps the search in the cheaper Pro SKU tier (identity/
        # location/status only). The public tool validates the requested tier.
        detail_level: str = kwargs.get("detail_level") or PLACES_DETAIL_LEVEL_FULL

        # Normalize min_rating: 0 means "no filter" (LLM often sends 0 as default)
        if min_rating is not None and min_rating == 0:
            min_rating = None

        # Validate min_rating range (Google Places API constraint)
        if min_rating is not None:
            if not (PLACES_MIN_RATING_MIN <= min_rating <= PLACES_MIN_RATING_MAX):
                raise ToolValidationError(
                    APIMessages.invalid_rating_range(PLACES_MIN_RATING_MIN, PLACES_MIN_RATING_MAX),
                    field="min_rating",
                )

        # Validate price_levels values (Google Places API constraint)
        if price_levels:
            invalid_levels = [p for p in price_levels if p not in PLACES_VALID_PRICE_LEVELS]
            if invalid_levels:
                raise ToolValidationError(
                    APIMessages.invalid_price_level(
                        invalid_levels, sorted(PLACES_VALID_PRICE_LEVELS)
                    ),
                    field="price_levels",
                )

        # Extract radius_meters early for condition check (will be validated later)
        raw_radius_param = kwargs.get("radius_meters")
        has_explicit_radius = isinstance(raw_radius_param, int) and raw_radius_param > 0

        # Flag: use geocoded location for API viewport restriction
        # Enabled when location + radius_meters: precise geographic search with viewport
        # Without this, location is appended to query text (semantic search = imprecise)
        needs_geocoded_viewport = location is not None and has_explicit_radius
        geocode_failed = False  # Track if geocode failed

        # Geocoded center for viewport restriction (when location + radius_meters)
        geocoded_lat: float | None = None
        geocoded_lon: float | None = None

        if needs_geocoded_viewport and location:
            # Geocode the location to get center for viewport restriction
            geocode_result = await forward_geocode(location)
            if geocode_result:
                geocoded_lat, geocoded_lon, _, _ = geocode_result
                logger.info(
                    "places_viewport_geocoded",
                    location_length=len(location),
                    radius_meters_param=raw_radius_param,
                )
            else:
                logger.warning("places_viewport_geocode_failed", location_length=len(location))
                # Fallback: disable geocoded viewport, use semantic search instead
                needs_geocoded_viewport = False
                geocode_failed = True

        # If explicit location provided, handle based on mode:
        # - Geocoded viewport mode: retain location text only when it is the sole criterion
        # - Normal mode: append to query for semantic search
        if location and location_supplies_query(query, place_type, needs_geocoded_viewport):
            if query:
                query = f"{query} {location}"
            else:
                query = f"{location}"
            logger.info(
                "places_search_explicit_location",
                original_query_length=len(kwargs.get("query", "")),
                location_length=len(location),
                combined_query_length=len(query),
            )

        # Handle max_results with caps
        raw_max_results = kwargs.get("max_results")
        default_max_results = settings.places_tool_default_max_results
        # Cap at domain-specific limit (PLACES_TOOL_DEFAULT_MAX_RESULTS = 20 for Google API)
        api_cap = settings.places_tool_default_max_results
        max_results = validate_positive_int_or_default(raw_max_results, default=default_max_results)
        if max_results > api_cap:
            # A clamp is a mechanical repair, never a defect (ADR-184): the bound is published
            # to the planner and to the loop's schema; a model that still exceeds it is said at INFO.
            logger.info(
                "places_search_limit_capped",
                requested_max_results=raw_max_results,
                capped_max_results=api_cap,
            )
            max_results = api_cap

        # Handle radius (search radius in meters)
        raw_radius = kwargs.get("radius_meters")
        radius_meters = validate_positive_int_or_default(
            raw_radius, default=settings.places_tool_default_radius_meters
        )

        # Get user language for i18n
        language = await get_user_language_safe(self.runtime)

        # Get user message for location phrase detection
        user_message: str = get_original_user_message(self.runtime)

        # Location for API restriction
        # When `location` parameter is provided by LLM/planner, trust it - no browser restriction
        # Browser restriction only used when no explicit location (implicit "nearby" queries)
        restriction_lat: float | None = None
        restriction_lon: float | None = None
        fallback_msg: str | None = None

        if not location:
            # No explicit location from LLM → use resolve_location for implicit queries
            resolved_location, fallback_msg = await resolve_location(
                self.runtime, user_message, language
            )
            if resolved_location:
                restriction_lat = resolved_location.lat
                restriction_lon = resolved_location.lon

        # Location for distance calculation
        # - Geocoded viewport mode with location: use geocoded center
        # - Geocoded viewport mode without location: use browser/home
        # - Normal mode: use browser/home (shows "X km from your location")
        distance_lat: float | None = None
        distance_lon: float | None = None
        distance_source: str | None = None

        if needs_geocoded_viewport and geocoded_lat is not None:
            # Geocoded viewport mode: use geocoded location for both distance and restriction
            distance_lat = geocoded_lat
            distance_lon = geocoded_lon
            distance_source = DistanceSource.SEARCH_LOCATION
            # Also use geocoded coords for restriction viewport
            restriction_lat = geocoded_lat
            restriction_lon = geocoded_lon
        else:
            # Shared implicit cascade: browser > last_known (opt-in, fresh) > home
            implicit_loc = await resolve_implicit_location(self.runtime)
            if implicit_loc:
                distance_lat = implicit_loc.lat
                distance_lon = implicit_loc.lon
                distance_source = implicit_loc.source

            # For geocoded viewport without explicit location, use the implicit center
            if needs_geocoded_viewport and distance_lat is not None:
                restriction_lat = distance_lat
                restriction_lon = distance_lon

        logger.info(
            "places_search_location_resolved",
            has_restriction_location=restriction_lat is not None,
            has_distance_location=distance_lat is not None,
            has_explicit_location=location is not None,
            needs_geocoded_viewport=needs_geocoded_viewport,
            restriction_source=(
                "geocoded" if geocoded_lat else ("browser" if restriction_lat else None)
            ),
            distance_source=distance_source,
            query_length=len(query) if query else 0,
            place_type=place_type,
            radius_meters=radius_meters,
        )

        # Decide which API to use based on parameters
        # Text Search: if query provided (semantic search)
        # Nearby Search: if no query but place_type provided (pure proximity)
        use_nearby_search = not query and place_type

        if use_nearby_search:
            # NEARBY SEARCH: Pure proximity search - requires user location
            # For nearby search, we MUST have a center point (user's location)
            if restriction_lat is None or restriction_lon is None:
                if fallback_msg:
                    return {
                        "success": False,
                        "error": "location_required",
                        "message": fallback_msg,
                    }
                return {
                    "success": False,
                    "error": "location_required",
                    "message": APIMessages.gps_required_for_nearby(normalize_language(language)),
                }

            # Parse place types
            types_list = [t.strip() for t in place_type.split(",") if t.strip()]

            result = await client.search_nearby(
                latitude=restriction_lat,
                longitude=restriction_lon,
                radius_meters=radius_meters,
                include_types=types_list if types_list else None,
                max_results=max_results,
                use_cache=not force_refresh,
                detail_level=detail_level,
            )

            # Format places with distance (use distance_lat/lon for display)
            formatted_places = [
                _format_place(
                    p,
                    center_lat=distance_lat,
                    center_lon=distance_lon,
                    distance_source=distance_source,
                    language=language,
                )
                for p in result.get("places", [])
            ]

            # Sort by distance (closest first) for nearby search
            formatted_places.sort(key=lambda x: x.get("distance_km", float("inf")))

            logger.info(
                "search_places_nearby_success",
                user_id=str(user_id),
                center_lat=restriction_lat,
                center_lon=restriction_lon,
                radius=radius_meters,
                results=len(formatted_places),
                place_types=types_list,
            )

            result_data: dict[str, Any] = {
                "places": formatted_places,
                "total": len(formatted_places),
                "search_mode": "nearby",
                "center": {"lat": restriction_lat, "lon": restriction_lon},
                "radius_meters": radius_meters,
                "filter_types": types_list if types_list else None,
            }

            # Add warning if geocoding failed for viewport restriction
            if geocode_failed:
                result_data["warning"] = (
                    f"Viewport restriction could not be applied: "
                    f"location '{location}' could not be geocoded."
                )

            return {
                "success": True,
                "data": result_data,
                "from_cache": cache_flag(result),
                "coverage": place_search_fields(detail_level),
            }

        else:
            # TEXT SEARCH: Semantic search with optional location restriction
            if not query:
                return {
                    "success": False,
                    "error": "query_required",
                    "message": "A search query is required.",
                }

            # Build location restriction (viewport) ONLY if we have a resolved location
            # When user specifies explicit location ("restaurants in Paris"), restriction_lat is None
            # and Google will interpret the city from the query directly
            location_restriction: dict[str, Any] | None = None
            if restriction_lat is not None and restriction_lon is not None:
                # Convert circle (center + radius) to viewport (bounding box)
                viewport = circle_to_viewport(restriction_lat, restriction_lon, radius_meters)
                location_restriction = viewport.to_dict()

            result = await client.search_text(
                query=query,
                max_results=max_results,
                include_type=place_type,
                location_restriction=location_restriction,  # None for explicit location queries
                open_now=open_now if open_now else None,
                min_rating=min_rating,
                price_levels=price_levels,
                use_cache=not force_refresh,
                detail_level=detail_level,
            )

            # Format places for output with distance calculation
            # - Geocoded viewport mode: distance from geocoded location
            # - Normal mode: distance from user's position (browser or home)
            formatted_places = [
                _format_place(
                    p,
                    center_lat=distance_lat,
                    center_lon=distance_lon,
                    distance_source=distance_source,
                    language=language,
                )
                for p in result.get("places", [])
            ]

            logger.info(
                "search_places_text_success",
                user_id=str(user_id),
                query_length=len(query),
                results=len(formatted_places),
                place_type=place_type if place_type else "none",
                has_location_restriction=location_restriction is not None,
                has_distance_location=distance_lat is not None,
                distance_source=distance_source,
                radius_meters=radius_meters,
            )

            response_data: dict[str, Any] = {
                "places": formatted_places,
                "total": len(formatted_places),
                "search_mode": "text",
                "query": query,
                "filter_type": place_type if place_type else None,
                "filter_open_now": open_now if open_now else None,
                "filter_min_rating": min_rating,
                "filter_price_levels": price_levels,
                "radius_meters": radius_meters if location_restriction else None,
            }

            # Add warning if geocoding failed for viewport restriction
            if geocode_failed:
                response_data["warning"] = (
                    f"Viewport restriction could not be applied: "
                    f"location '{location}' could not be geocoded."
                )

            return {
                "success": True,
                "data": response_data,
                "from_cache": cache_flag(result),
                "coverage": place_search_fields(detail_level),
            }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Format search places as Data Registry UnifiedToolOutput."""
        if not result.get("success"):
            return UnifiedToolOutput.failure(
                message=result.get("message", "Search places request failed"),
                error_code=result.get("error"),
                metadata={"status": "error"},
            )

        data = result.get("data", {})
        places = data.get("places", [])
        query = data.get("query", "")
        search_mode = data.get("search_mode", "search")

        # Use mixin to build standardized output
        return self.build_places_output(
            places=places,
            query=query,
            from_cache=result.get("from_cache", False),
            operation=search_mode,
            center=data.get("center"),
            radius=data.get("radius_meters"),
            coverage=result.get("coverage"),
        )


# Create tool instance (singleton pattern for class-based tool)
_search_places_tool_instance = SearchPlacesTool()


# ============================================================================
# TOOL 3: PLACE DETAILS (Class-based with OAuth)
# ============================================================================


class GetPlaceDetailsTool(ToolOutputMixin, ConnectorTool[GooglePlacesClient]):
    """
    Get place details tool using ConnectorTool architecture with global API Key.

    Retrieves comprehensive details for a specific place.

    MULTI-ORDINAL FIX (2026-01-01): Supports batch mode for multi-reference queries.
    - Single mode: place_id="abc123" → fetch one place
    - Batch mode: place_ids=["abc123", "def456"] → fetch multiple places in parallel,
      each shaped by the same ``_fetch_details`` door as a single fetch
    """

    connector_type = ConnectorType.GOOGLE_PLACES
    client_class = GooglePlacesClient
    registry_enabled = True  # Enable Data Registry mode
    uses_global_api_key = True  # Uses global GOOGLE_API_KEY instead of OAuth

    def __init__(self) -> None:
        """Initialize place details tool."""
        super().__init__(tool_name="get_places_tool", operation="details")

    async def execute_api_call(
        self,
        client: GooglePlacesClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute get place details API call.

        MULTI-ORDINAL FIX (2026-01-01): Routes to single or batch mode based on parameters.
        - If place_ids is provided (non-empty list) → batch mode
        - If place_id is provided → single mode
        - Both provided → batch mode takes precedence
        """
        place_id: str | None = kwargs.get("place_id")
        place_ids: list[str] | None = kwargs.get("place_ids")
        force_refresh: bool = kwargs.get("force_refresh", False)

        # Determine mode: batch takes precedence
        if place_ids and len(place_ids) > 0:
            return await self._execute_batch(client, user_id, place_ids, force_refresh)
        elif place_id:
            return await self._execute_single(client, user_id, place_id, force_refresh)
        else:
            raise ValueError("Either place_id or place_ids must be provided")

    async def _fetch_details(
        self,
        client: GooglePlacesClient,
        place_id: str,
        *,
        use_cache: bool,
        language: str,
        position: ResolvedLocation | None,
    ) -> tuple[dict[str, Any], bool | None]:
        """Fetch ONE place and shape it as every place-details card reads it.

        The single fetch and the batch both go through this door, so a place
        fetched with others reads exactly as a place fetched alone. The batch
        used to build a "simplified" dict of its own: it paid the full details
        field mask yet kept neither the photos, the hours, the summary, the
        reviews nor the paid attributes, and skipped the Street View hero. The
        registry merging last-write-wins per place id, a batch run after a
        search replaced the search's photo-bearing item with an imageless one
        (production turn, 2026-12-04).

        Args:
            client: Google Places client.
            place_id: Google Place ID.
            use_cache: Whether the client may answer from its Redis cache.
            language: User language for the localized derived fields.
            position: The user's implicit position (distance origin), if known.

        Returns:
            The normalized details and the cache provenance of the answer.
        """
        place = await client.get_place_details(place_id=place_id, use_cache=use_cache)
        # Normalize via the shared details formatter (2026-08 audit: the paid
        # Enterprise + Atmosphere attributes must reach the card).
        details = format_place_details(
            place,
            language=language,
            center_lat=position.lat if position else None,
            center_lon=position.lon if position else None,
            distance_source=position.source if position else None,
        )
        # Street View hero fallback (lot SV): only when Places has no photo.
        await apply_street_view_fallback(details)
        return details, cache_flag(place)

    async def _execute_single(
        self,
        client: GooglePlacesClient,
        user_id: UUID,
        place_id: str,
        force_refresh: bool,
    ) -> dict[str, Any]:
        """Execute single place details fetch."""
        from src.domains.agents.tools.location_resolution import resolve_implicit_location
        from src.domains.agents.tools.runtime_helpers import get_user_language_safe

        # Get user language for i18n
        language = await get_user_language_safe(self.runtime)

        # User location for distance calculation — shared implicit cascade
        # (browser > last_known > home)
        position = await resolve_implicit_location(self.runtime)

        details, from_cache = await self._fetch_details(
            client,
            place_id,
            use_cache=not force_refresh,
            language=language,
            position=position,
        )

        # Air quality AT THE PLACE (2026-08) — detail only, fail-quiet. Reuses
        # the tool's own dependency resolution (no second lookup path). Never
        # in a batch: a list does not fire one billed call pair per place.
        _injected, deps = self._get_deps_or_fallback(self.runtime)
        if deps is not None:
            await attach_place_air_quality(
                details, await deps.get_connector_service(), user_id, language
            )

        logger.info(
            "get_place_details_success",
            user_id=str(user_id),
            place_id=place_id,
            has_distance=position is not None,
        )

        coverage = list(PLACE_DETAILS_FIELDS)
        if details.get("has_air_quality"):
            # A batch never reads it: a later batch of the place keeps this card.
            coverage.append(_COVERAGE_AIR_QUALITY)
        return {
            "success": True,
            "data": details,
            "mode": "single",
            "from_cache": from_cache,
            "coverage": coverage,
        }

    async def _execute_batch(
        self,
        client: GooglePlacesClient,
        user_id: UUID,
        place_ids: list[str],
        force_refresh: bool,
    ) -> dict[str, Any]:
        """Execute batch place details fetch using asyncio.gather for parallelism.

        MULTI-ORDINAL FIX (2026-01-01): Added for multi-reference queries.
        """
        import asyncio

        from src.domains.agents.tools.location_resolution import resolve_implicit_location
        from src.domains.agents.tools.runtime_helpers import get_user_language_safe

        # Get user language for i18n
        language = await get_user_language_safe(self.runtime)

        # User location for distance calculation — shared implicit cascade
        # (browser > last_known > home)
        position = await resolve_implicit_location(self.runtime)

        # Fetch all places in parallel
        cache_flags: dict[str, bool | None] = {}

        async def fetch_single(
            pid: str,
        ) -> tuple[str, dict[str, Any] | None, str | None, bool | None]:
            """Return one place's id, details, failure kind and cache provenance."""
            try:
                details, from_cache = await self._fetch_details(
                    client,
                    pid,
                    use_cache=not force_refresh,
                    language=language,
                    position=position,
                )
                return (pid, details, None, from_cache)
            except Exception as error:
                # Its kind, never its words: a provider's text can quote the request (ADR-317).
                kind = type(error).__name__
                logger.warning("get_place_details_batch_item_failed", place_id=pid, error_type=kind)
                return (pid, None, kind, None)

        results = await asyncio.gather(*[fetch_single(pid) for pid in place_ids])

        # Collect successful places and errors
        places: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        for pid, place_data, error, from_cache in results:
            if place_data:
                places.append(place_data)
                cache_flags[place_data.get("id", "")] = from_cache
            if error:
                errors.append({"place_id": pid, "error_type": error})

        logger.info(
            "get_place_details_batch_success",
            user_id=str(user_id),
            requested_count=len(place_ids),
            success_count=len(places),
            error_count=len(errors),
        )

        return {
            "success": True,
            "data": places,
            "place_ids": place_ids,
            "mode": "batch",
            "errors": errors if errors else None,
            "from_cache": any_cached(cache_flags.values()),
            "cache_flags": cache_flags,
            "coverage": list(PLACE_DETAILS_FIELDS),
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Format place details as Data Registry UnifiedToolOutput.

        MULTI-ORDINAL FIX (2026-01-01): Handles both single and batch modes.
        - Single mode: One place in registry with full details
        - Batch mode: Multiple places in registry, errors in metadata
        """
        if not result.get("success"):
            return UnifiedToolOutput.failure(
                message=result.get("message", "Get place details request failed"),
                error_code=result.get("error"),
                metadata={"status": "error"},
            )

        mode = result.get("mode", "single")
        data = result.get("data", {})

        if mode == "batch":
            # Batch mode: data is a list of places
            places = data if isinstance(data, list) else []
            place_ids = result.get("place_ids", [])
            errors = result.get("errors")

            output = self.build_places_output(
                places=places,
                operation="details",
                from_cache=result.get("from_cache", False),
                cache_flags=result.get("cache_flags"),
                coverage=result.get("coverage"),
            )

            # Build batch summary
            summary_lines = [f"Place details retrieved: {len(places)} place(s)"]
            for i, p in enumerate(places[:5], 1):
                name = p.get("name") or "?"
                address = p.get("address", "")[:30]
                summary_lines.append(f'{i}. "{name}" - {address}')
            if len(places) > 5:
                summary_lines.append(f"... and {len(places) - 5} more")

            output.message = "\n".join(summary_lines)
            output.metadata["place_ids"] = place_ids
            output.metadata["mode"] = "batch"
            if errors:
                output.metadata["errors"] = errors

            return output

        # Single mode: data is a single place dict
        details = data if isinstance(data, dict) else {}
        output = self.build_places_output(
            places=[details],
            operation="details",
            from_cache=result.get("from_cache", False),
            coverage=result.get("coverage"),
        )
        output.metadata["mode"] = "single"
        return output


# Create tool instance
_get_place_details_tool_instance = GetPlaceDetailsTool()


# ============================================================================
# TOOL 4: LIST PLACES (Class-based with OAuth)
# ============================================================================


class ListPlacesTool(ToolOutputMixin, ConnectorTool[GooglePlacesClient]):
    """
    Refuse a Places request that supplies no searchable criterion.
    """

    connector_type = ConnectorType.GOOGLE_PLACES
    client_class = GooglePlacesClient
    registry_enabled = True  # Enable Data Registry mode
    uses_global_api_key = True  # Uses global GOOGLE_API_KEY instead of OAuth

    def __init__(self) -> None:
        """Initialize list places tool."""
        super().__init__(tool_name="get_places_tool", operation="list")

    async def execute_api_call(
        self,
        client: GooglePlacesClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Reject a places lookup that carries no search criteria.

        This branch is reached when ``get_places_tool`` is called with no query,
        place type, location or place ID. The Google Places API has no "list all
        nearby places" primitive — a search needs at least one criterion — so
        returning an empty list here would be a fake success (F033): the LLM would
        report "no places found" when the real issue is a missing criterion.
        Surface an explicit, localized business error instead.
        """
        from src.domains.agents.tools.runtime_helpers import get_user_language_safe

        language = normalize_language(await get_user_language_safe(self.runtime))
        logger.info("list_places_no_search_criteria", user_id=str(user_id))
        return {
            "success": False,
            "error": "search_criteria_required",
            "message": APIMessages.places_search_criteria_required(language),
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Format list places as Data Registry UnifiedToolOutput."""
        if not result.get("success"):
            return UnifiedToolOutput.failure(
                message=result.get("message", "List places request failed"),
                error_code=result.get("error"),
                metadata={"status": "error"},
            )

        data = result.get("data", {})
        places = data.get("places", [])

        return self.build_places_output(
            places=places,
            operation="list",
        )


# Create tool instance
_list_places_tool_instance = ListPlacesTool()


# ============================================================================
# TOOL 5: GET CURRENT LOCATION (Reverse Geocoding)
# ============================================================================


class LocationItem(BaseModel):
    """Schema for current location data in context registry."""

    formatted_address: str  # Full address string
    locality: str | None = None  # City/town
    country: str | None = None  # Country name
    postal_code: str | None = None  # ZIP/postal code
    latitude: float  # Latitude coordinate
    longitude: float  # Longitude coordinate
    static_map_url: str | None = None  # Proxy URL for static map image
    street_view_url: str | None = None  # Proxy URL when imagery exists (lot SV)


# Register Location context type for Data Registry support
ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_LOCATION,
        agent_name=AGENT_PLACE,
        item_schema=LocationItem,
        primary_id_field="formatted_address",
        display_name_field="formatted_address",
        reference_fields=["locality", "country"],
        icon="📍",
    )
)


class GetCurrentLocationTool(ToolOutputMixin, ConnectorTool[GooglePlacesClient]):
    """
    Get the user's resolved location using reverse geocoding.

    Uses the shared browser, fresh last-known, then configured-home cascade
    and Google Geocoding API, retaining the selected source in its answer.
    """

    connector_type = ConnectorType.GOOGLE_PLACES
    client_class = GooglePlacesClient
    registry_enabled = True  # Enable Data Registry mode
    uses_global_api_key = True  # Uses global GOOGLE_API_KEY instead of OAuth

    def __init__(self) -> None:
        """Initialize get current location tool."""
        super().__init__(tool_name="get_current_location_tool", operation="location")

    async def execute_api_call(
        self,
        client: GooglePlacesClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute reverse geocoding to get current address."""
        from src.domains.agents.tools.location_resolution import resolve_implicit_location
        from src.domains.agents.tools.runtime_helpers import get_user_language_safe
        from src.domains.agents.utils.i18n_location import get_fallback_message

        # Get user language for i18n
        language = await get_user_language_safe(self.runtime)

        resolved_loc = await resolve_implicit_location(self.runtime)

        if not resolved_loc:
            # No live, fresh stored or configured-home position is available.
            fallback_msg = get_fallback_message(language)
            logger.warning(
                "get_current_location_no_geolocation",
                user_id=str(user_id),
                language=language,
            )
            return {
                "success": False,
                "error": "geolocation_unavailable",
                "message": fallback_msg,
            }

        latitude = resolved_loc.lat
        longitude = resolved_loc.lon

        # No PII at INFO: coordinates are contents (DEBUG only).
        logger.info(
            "get_current_location_starting",
            user_id=str(user_id),
            source=resolved_loc.source,
        )
        logger.debug(
            "get_current_location_coordinates",
            user_id=str(user_id),
            latitude=latitude,
            longitude=longitude,
        )

        # Perform reverse geocoding
        geocode_result = await client.reverse_geocode(
            latitude=latitude,
            longitude=longitude,
        )

        if not geocode_result.get("success"):
            logger.warning(
                "get_current_location_geocode_failed",
                user_id=str(user_id),
                status=geocode_result.get("status"),
                error=geocode_result.get("error_message"),
            )
            return {
                "success": False,
                "error": "geocoding_failed",
                "message": geocode_result.get("error_message", "Reverse geocoding failed"),
                "location": {"lat": latitude, "lon": longitude},
            }

        # Build location response
        location_data = {
            "formatted_address": geocode_result.get("formatted_address", ""),
            "street_number": geocode_result.get("street_number"),
            "route": geocode_result.get("route"),
            "locality": geocode_result.get("locality"),
            "administrative_area_level_1": geocode_result.get("administrative_area_level_1"),
            "administrative_area_level_2": geocode_result.get("administrative_area_level_2"),
            "country": geocode_result.get("country"),
            "country_code": geocode_result.get("country_code"),
            "postal_code": geocode_result.get("postal_code"),
            "place_id": geocode_result.get("place_id"),
            "location": {
                "lat": latitude,
                "lon": longitude,
            },
            "location_type": geocode_result.get("location_type"),
            "source": {
                "browser": "browser_geolocation",
                "last_known": "last_known_location",
                "home": "home_location",
            }[resolved_loc.source],
            # Age of a persisted position, so the answer can state it instead
            # of presenting a dated point as the current one.
            "as_of": (resolved_loc.as_of.isoformat() if resolved_loc.as_of else None),
        }

        # Street View thumbnail (lot SV): only set when the FREE metadata
        # endpoint confirmed imagery exists at this point.
        from src.domains.connectors.street_view import street_view_thumbnail_url

        location_data["street_view_url"] = await street_view_thumbnail_url(latitude, longitude)

        # No PII at INFO: the address is content (DEBUG only), counters at INFO.
        logger.info("get_current_location_success", user_id=str(user_id))
        logger.debug(
            "get_current_location_details",
            user_id=str(user_id),
            formatted_address=location_data["formatted_address"][:50],
            locality=location_data.get("locality"),
            country=location_data.get("country"),
        )

        return {
            "success": True,
            "data": location_data,
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Format location as Data Registry UnifiedToolOutput."""
        from src.domains.agents.data_registry.models import (
            RegistryItem,
            RegistryItemMeta,
            RegistryItemType,
            generate_registry_id,
        )

        if not result.get("success"):
            return UnifiedToolOutput.failure(
                message=result.get("message", "Could not determine current location"),
                error_code=result.get("error"),
                metadata={"status": "error"},
            )

        data = result.get("data", {})
        location = data.get("location")
        if not isinstance(location, dict) or any(
            location.get(key) is None for key in ("lat", "lon")
        ):
            return UnifiedToolOutput.failure(
                message="Location response has no coordinates",
                error_code=ToolErrorCode.INVALID_RESPONSE_FORMAT,
            )

        # Concise LLM scaffolding summary. Language-free technical markers
        # (English), never inline French: the model answers in the user's
        # language from these fields (CLAUDE.md, i18n & prompts).
        parts = []
        if data.get("formatted_address"):
            parts.append(f"Address: {data['formatted_address']}")
        if data.get("locality"):
            parts.append(f"City: {data['locality']}")
        if data.get("country"):
            parts.append(f"Country: {data['country']}")
        if data.get("location"):
            loc = data["location"]
            parts.append(f"Coordinates: {loc.get('lat'):.6f}, {loc.get('lon'):.6f}")
        parts.append(f"Source: {data.get('source', 'unknown')}")
        if data.get("as_of"):
            # Language-free technical marker: the model states the position's
            # age in the user's language instead of claiming it is live.
            parts.append(f"Source: last known position, captured at {data['as_of']} (not live)")

        summary = "\n".join(parts) if parts else "Current location resolved"

        # Prepare registry update for frontend rendering
        lat = location["lat"]
        lon = location["lon"]

        # Build static map URL via proxy (API key hidden server-side); the map
        # is billed when fetched and counted then, on this turn (signed run id).
        location_static_map_url: str | None = None
        if lat is not None and lon is not None:
            location_static_map_url = with_attribution(
                f"/api/v1/connectors/google-location/static-map?lat={lat}&lng={lon}"
            )

        location_item = LocationItem(
            formatted_address=data.get("formatted_address", ""),
            locality=data.get("locality"),
            country=data.get("country"),
            postal_code=data.get("postal_code"),
            latitude=lat,
            longitude=lon,
            static_map_url=location_static_map_url,
            street_view_url=data.get("street_view_url"),
        )

        # Generate unique registry ID for this location
        registry_id = generate_registry_id(
            RegistryItemType.LOCATION,
            f"{location_item.latitude}_{location_item.longitude}",
        )

        # Create proper RegistryItem
        registry_item = RegistryItem(
            id=registry_id,
            type=RegistryItemType.LOCATION,
            payload=location_item.model_dump(),
            meta=RegistryItemMeta(
                source="google_geocoding",
                domain=CONTEXT_DOMAIN_LOCATION,
                tool_name="get_current_location_tool",
            ),
        )

        return UnifiedToolOutput.data_success(
            message=summary,
            registry_updates={
                registry_id: registry_item,
            },
            metadata={
                "status": "success",
                "location_type": data.get("location_type"),
                "source": data.get("source"),
                "as_of": data.get("as_of"),
            },
        )


# Create tool instance
_get_current_location_tool_instance = GetCurrentLocationTool()


@connector_tool(
    name="get_current_location",
    agent_name=AGENT_PLACE,
    context_domain=CONTEXT_DOMAIN_LOCATION,
    category="read",
)
async def get_current_location_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
) -> UnifiedToolOutput:
    """
    Get user's current location using browser geolocation and reverse geocoding.

    This tool answers questions like:
    - "Where am I?"
    - "What address am I at?"
    - "What is my current position?"

    Uses WiFi-based browser geolocation to get coordinates, then performs
    reverse geocoding via Google Geocoding API to get the full address.

    IMPORTANT: This tool requires:
    1. Browser geolocation to be enabled (user permission required)
    2. Google Places connector to be activated

    Args:
        runtime: Tool runtime (injected)

    Returns:
        Current location with full address details including:
        - Formatted address
        - City/locality
        - Country
        - Postal code
        - GPS coordinates

    Examples:
        User: "Where am I?"
        User: "What's my current address?"
        User: "Which address am I at?"
    """
    return await _get_current_location_tool_instance.execute(runtime=runtime)


# ============================================================================
# ============================================================================
# UNIFIED TOOL: GET PLACES (v2.0 - replaces search + details)
# ============================================================================


@connector_tool(
    name="get_places",
    agent_name=AGENT_PLACE,
    context_domain=CONTEXT_DOMAIN_PLACES,
    category="read",
)
async def get_places_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    query: str | None = None,
    location: str | None = None,
    place_id: str | None = None,
    place_ids: list[str] | None = None,
    place_type: str | None = None,
    max_results: int | None = None,
    radius_meters: int | None = None,
    open_now: bool = False,
    min_rating: float | None = None,
    price_levels: list[str] | None = None,
    force_refresh: bool = False,
    detail_level: Annotated[
        PlacesDetailLevel,
        "Search tier: full (default) or lite (identity/address/location/status, cheaper). "
        "Place ID lookups require full; lite is supported only for searches.",
    ] = PLACES_DETAIL_LEVEL_FULL,
) -> UnifiedToolOutput:
    """
    Get places with full details - unified search and retrieval.

    Names and details come in the user's language (the run's context).

    Architecture Simplification (2026-01):
    - Replaces search_places_tool + get_place_details_tool
    - Search offers full details or the cheaper identity-only lite tier.
    - Supports query mode (search) OR ID mode (direct fetch)

    Modes:
    - Query mode: get_places_tool(query="restaurant") → search + return full details
    - ID mode: get_places_tool(place_id="abc123") → fetch specific place
    - Batch mode: get_places_tool(place_ids=["abc", "def"]) → fetch multiple
    - Type mode: get_places_tool(place_type="restaurant") → nearby by type
    - No criteria: get_places_tool() → explicit business error (a query, type,
      location or place ID is required; the Places API cannot "list everything")

    Args:
        runtime: Runtime dependencies injected automatically.
        query: Search term (name, type, area) - triggers search mode.
        location: Physical address for proximity search (e.g., "Paris", "75001").
            When used with radius_meters, enables viewport restriction via geocoding.
            Semantic type: physical_address - triggers contacts resolution for person references.
        place_id: Single place ID for direct fetch.
        place_ids: Multiple place IDs for batch fetch.
        place_type: Filter by place type (restaurant, pharmacy, etc.).
        max_results: How many results; the published maximum is also the default.
        radius_meters: Maximum distance / search radius in meters.
        open_now: Filter to only show places currently open (default False).
        min_rating: Minimum rating filter (1.0-5.0). Only returns places with rating >= this value.
        price_levels: Price level filter list. Valid values:
            PRICE_LEVEL_INEXPENSIVE, PRICE_LEVEL_MODERATE,
            PRICE_LEVEL_EXPENSIVE, PRICE_LEVEL_VERY_EXPENSIVE
        force_refresh: Bypass cache (default False).
        detail_level: Search tier; ID and batch-ID lookups require full.

    Returns:
        UnifiedToolOutput with registry items containing place data.

    Examples:
        - get_places_tool(query="open cafes", open_now=True)
        - get_places_tool(query="restaurant", min_rating=4.0)
        - get_places_tool(query="bar", price_levels=["PRICE_LEVEL_MODERATE"])
    """
    if detail_level not in (PLACES_DETAIL_LEVEL_FULL, PLACES_DETAIL_LEVEL_LITE):
        return UnifiedToolOutput.failure(
            message="detail_level must be full or lite.", error_code="INVALID_INPUT"
        )
    # Empty criteria do not select a provider mode or consume a paid API call.
    criteria = normalized_criteria(query, location, place_type, place_id, place_ids)
    valid, _ = validate_required_params("get_places_tool", criteria)
    if not valid:
        return await _list_places_tool_instance.execute(runtime=runtime)
    # Route to appropriate implementation based on parameters
    if criteria["place_id"] or criteria["place_ids"]:
        if detail_level != PLACES_DETAIL_LEVEL_FULL:
            return UnifiedToolOutput.failure(
                message="Place ID lookups require detail_level='full'; lite is search-only.",
                error_code="INVALID_INPUT",
            )
        # ID mode: direct fetch with full details
        return await _get_place_details_tool_instance.execute(
            runtime=runtime,
            place_id=criteria["place_id"],
            place_ids=criteria["place_ids"],
            force_refresh=force_refresh,
        )
    # The shared declaration admitted a query, type or location criterion.
    return await _search_places_tool_instance.execute(
        runtime=runtime,
        query=criteria["query"] or "",
        location=criteria["location"],
        max_results=max_results,
        place_type=criteria["place_type"],
        radius_meters=radius_meters,
        open_now=open_now,
        min_rating=min_rating,
        price_levels=price_levels,
        force_refresh=force_refresh,
        detail_level=detail_level,
    )


# ============================================================================
# EXPORTS
# ============================================================================

__all__ = [
    # Unified tool (v2.0 - replaces search + details)
    "get_places_tool",
    # Other tools
    "get_current_location_tool",  # Reverse geocoding tool
    # Tool classes (for advanced usage)
    "SearchPlacesTool",
    "GetPlaceDetailsTool",
    "ListPlacesTool",
    "GetCurrentLocationTool",
]
