"""
Catalogue manifests for Google Routes tools.

Provides directions, travel times, and route optimization capabilities.
Uses global API key (GOOGLE_API_KEY) - no per-user OAuth required.

Features:
- Route computation with traffic awareness
- Multiple travel modes (car, walk, bike, transit, motorcycle)
- Route modifiers (avoid tolls, highways, ferries)
- Route matrix for multi-point optimization
- Auto-resolution of origin from browser geolocation or home address
- HITL conditional triggering for significant routes (>20km)
"""

from src.core.config import settings
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.consumer_roles import (
    CHAIN_A_PLACE,
    PLACE,
    PLACE_LIST_ITEMS,
    PLACE_OR_OWN_POSITION,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
)

# ============================================================================
# 1. GET ROUTE (Directions)
# ============================================================================
_get_route_desc = (
    "**Tool: get_route_tool** - Get directions and travel time between two locations.\n"
    "\n"
    "**MODES**:\n"
    "- DRIVE - Default, traffic-aware, car\n"
    "- WALK - Walking directions, feet, foot\n"
    "- BICYCLE - Cycling directions\n"
    "- TRANSIT - Public transportation, subway\n"
    "- TWO_WHEELER - Motorcycle directions, scooter\n"
    "\n"
    "**ORIGIN AUTO-RESOLUTION**:\n"
    "If origin is not specified or 'auto', resolved from:\n"
    "1. Browser geolocation (current position)\n"
    "2. User's home address (if configured)\n"
    "\n"
    "**ROUTE MODIFIERS**:\n"
    "- avoid_tolls: Skip toll roads\n"
    "- avoid_highways: Skip highways\n"
    "- avoid_ferries: Skip ferries\n"
    "\n"
    "**COMMON USE CASES**:\n"
    "- 'How to get to Lyon?' → get_route_tool(destination='Lyon')\n"
    "- 'Paris to Marseille by train' → get_route_tool(origin='Paris', destination='Marseille', travel_mode='TRANSIT')\n"
    "- 'Go to work avoiding tolls' → get_route_tool(destination='work', avoid_tolls=True)\n"
    "- 'Travel time to Nice' → get_route_tool(destination='Nice')\n"
    "\n"
    "**RETURNS**: Distance, duration, traffic conditions, turn-by-turn steps, Google Maps link and display-only map preview."
)

get_route_catalogue_manifest = ToolManifest(
    name="get_route_tool",
    tool_category="search",
    concurrency_safe=True,
    result_reuse_ttl_seconds=30,
    agent="route_agent",
    description=_get_route_desc,
    # Discriminant phrases - Route and direction queries
    semantic_keywords=[
        # Direction requests (English)
        "provide the route to address",
        "search the route",
        "search the itinerary",
        "search the direction",
        "provide the itinerary",
        "directions to destination address",
        "how to get from here to there",
        "route to location by car",
        "direction to location by subway",
        "travel time and distance to place",
        "navigate to address with GPS",
        # Transport modes
        "driving directions by car automobile",
        "walking route on foot pedestrian",
        "cycling path bicycle bike",
        "public transit bus metro train subway",
        # Route preferences
        "avoid toll roads no tolls",
        "avoid highways no motorway",
        "fastest route quickest path",
        "shortest distance route",
        # Traffic awareness
        "traffic conditions on route",
        "travel time with current traffic",
        "best time to leave depart",
    ],
    parameters=[
        ParameterSchema(
            name="destination",
            type="string",
            required=True,
            description="Physical address, place name, or coordinates. MUST be an address, NOT a person's name. For directions to a person, first get their address from contacts. "
            + CHAIN_A_PLACE,
            semantic_type="physical_address",
            semantic_role=PLACE,
        ),
        ParameterSchema(
            name="origin",
            type="string",
            required=False,
            description="Starting point (physical address or coordinates). If empty or 'auto', uses current location or home. Default: auto. "
            + CHAIN_A_PLACE,
            semantic_type="physical_address",
            semantic_role=PLACE_OR_OWN_POSITION,
        ),
        ParameterSchema(
            name="travel_mode",
            type="string",
            required=False,
            description="Travel mode: DRIVE, WALK, BICYCLE, TRANSIT, TWO_WHEELER. Default: DRIVE.",
            semantic_type="travel_mode",
        ),
        ParameterSchema(
            name="avoid_tolls",
            type="boolean",
            required=False,
            description="Avoid toll roads. Default: False.",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="avoid_highways",
            type="boolean",
            required=False,
            description="Avoid highways. Default: False.",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="avoid_ferries",
            type="boolean",
            required=False,
            description="Avoid ferries. Default: False.",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="departure_time",
            type="string",
            required=False,
            description=(
                "Departure time in ISO 8601 format for traffic prediction. "
                "Example: '2025-01-15T08:00:00Z'. Mutually exclusive with arrival_time."
            ),
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="arrival_time",
            type="string",
            required=False,
            description=(
                "Target arrival time in ISO 8601 format (when you need to BE THERE). "
                "For routes to CALENDAR EVENTS, use the event's start_datetime. "
                "The system calculates suggested departure time. "
                "Mutually exclusive with departure_time."
            ),
            semantic_type="event_start_datetime",
        ),
        ParameterSchema(
            name="waypoints",
            type="array",
            # Judged as a whole (a ``[*]`` reference): the tool takes ``list | None``, whose
            # items sit under a union branch a manifest item cannot mirror (ADR-335, 16).
            schema={
                "type": "array",
                "items": {"type": "string", "x-semantic-type": "physical_address"},
            },
            required=False,
            description=f"Intermediate stops (max {settings.routes_max_waypoints} nonempty stops after trimming). Example: ['Dijon', 'Mâcon']. "
            + CHAIN_A_PLACE,
            semantic_type="physical_address",
            semantic_role=PLACE,
        ),
        ParameterSchema(
            name="optimize_waypoints",
            type="boolean",
            required=False,
            description="Reorder waypoints for optimal route. Default: False.",
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="route",
            type="object",
            description="Route information",
            semantic_type="Route",
        ),
        OutputFieldSchema(
            path="route.origin",
            type="string",
            description="Origin address",
            semantic_type="physical_address",  # Cross-domain: weather/places at origin
        ),
        OutputFieldSchema(
            path="route.destination",
            type="string",
            description="Destination address",
            semantic_type="physical_address",  # Cross-domain: "weather at destination"
        ),
        OutputFieldSchema(
            path="route.travel_mode",
            type="string",
            description="Travel mode used",
            semantic_type="travel_mode",
        ),
        OutputFieldSchema(
            path="route.distance_km",
            type="number",
            description="Distance in kilometers",
            semantic_type="distance",
        ),
        OutputFieldSchema(
            path="route.duration_minutes",
            type="integer",
            description="Duration in minutes",
            semantic_type="duration_minutes",
        ),
        OutputFieldSchema(
            path="route.duration_formatted",
            type="string",
            description="Human-readable duration (e.g., '2h 30min')",
            semantic_type="formatted_time",
        ),
        OutputFieldSchema(
            path="route.duration_in_traffic_minutes",
            type="integer",
            nullable=True,
            description="Duration with traffic",
            semantic_type="duration_minutes",
        ),
        OutputFieldSchema(
            path="route.traffic_conditions",
            type="string",
            nullable=True,
            description="Traffic level: NORMAL, LIGHT, MODERATE, HEAVY",
            semantic_type="traffic_condition",
        ),
        # Polyline is display-only registry metadata, not a planner binding output.
        OutputFieldSchema(
            path="route.steps",
            type="array",
            description="Turn-by-turn navigation steps",
            semantic_type="navigation_steps",
        ),
        OutputFieldSchema(
            path="route.maps_url",
            type="string",
            description="Google Maps URL for directions",
            semantic_type="google_maps_url",
        ),
        OutputFieldSchema(
            path="route.is_arrival_based",
            type="boolean",
            description="True if route was calculated based on arrival_time",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the route was computed to arrive by a time"
            ),
        ),
        OutputFieldSchema(
            path="route.target_arrival_time",
            type="string",
            nullable=True,
            description="Target arrival time (ISO 8601) when is_arrival_based=true",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="route.target_arrival_formatted",
            type="string",
            nullable=True,
            description="Human-readable target arrival time",
            semantic_type="formatted_time",
        ),
        OutputFieldSchema(
            path="route.suggested_departure_time",
            type="string",
            nullable=True,
            description="Suggested departure time (ISO 8601) to arrive on time",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="route.suggested_departure_formatted",
            type="string",
            nullable=True,
            description="Human-readable suggested departure time",
            semantic_type="formatted_time",
        ),
        # `alternatives_count` IS computed (routes_tools._format_route_response)
        # but stays nested beside `route` and never reaches the step result, so
        # `$steps.X.alternatives_count` resolves to nothing. Declared here it
        # read as a promise; removed, the contract matches the execution.
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=600, est_cost_usd=0.007, est_latency_ms=800),
    permissions=PermissionProfile(
        required_scopes=[],
        hitl_required=False,  # HITL conditionally triggered based on distance
        data_classification="PUBLIC",
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="routes",
    reference_examples=[
        "route.distance_km",
        "route.duration_formatted",
        "route.traffic_conditions",
        "route.maps_url",
    ],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🗺️", i18n_key="get_route", visible=True, category="tool"),
)


# ============================================================================
# 2. GET ROUTE MATRIX (Distance/Duration Matrix)
# ============================================================================
_get_route_matrix_desc = (
    "**Tool: get_route_matrix_tool** - Compute distance/duration matrix between multiple locations.\n"
    "\n"
    "**USE CASES**:\n"
    "- Find nearest location from multiple options\n"
    "- Optimize delivery routes\n"
    "- Compare travel times from different starting points\n"
    "- Plan multi-stop trips\n"
    "\n"
    "**LIMITS**:\n"
    f"- Nonempty origins and destinations; their count product is at most {settings.routes_max_matrix_elements} elements.\n"
    "\n"
    "**COMMON USE CASES**:\n"
    "- 'Which warehouse is closest?' → get_route_matrix_tool(origins=['Warehouse A', 'Warehouse B'], destinations=['Client'])\n"
    "- 'Travel time to 3 clients from Paris' → get_route_matrix_tool(origins=['Paris'], destinations=['Client1', 'Client2', 'Client3'])\n"
    "- 'Optimal order to visit these addresses' → Use response optimal_order field\n"
    "\n"
    "**RETURNS**: Matrix of distances and durations, optimal order (if applicable)."
)

get_route_matrix_catalogue_manifest = ToolManifest(
    name="get_route_matrix_tool",
    result_class="RouteMatrix",
    tool_category="search",
    agent="route_agent",
    description=_get_route_matrix_desc,
    # Discriminant phrases - Matrix and optimization queries
    semantic_keywords=[
        # Nearest location queries
        "find nearest location closest place",
        "which is closer nearer destination",
        "shortest distance from multiple origins",
        "compare distances to destinations",
        # Route optimization
        "optimize delivery route order",
        "best order to visit locations",
        "optimal sequence for stops",
        "traveling salesman multi-stop",
        # Matrix calculations
        "distance matrix between locations",
        "travel time comparison table",
        "compare routes from different starts",
    ],
    parameters=[
        ParameterSchema(
            name="origins",
            type="array",
            schema={
                "type": "array",
                "items": PLACE_LIST_ITEMS,
            },
            required=True,
            description=f"Nonempty starting addresses; origins x destinations <= {settings.routes_max_matrix_elements}. Example: ['Paris', 'Lyon']. "
            + CHAIN_A_PLACE,
            semantic_type="physical_address",
            semantic_role=PLACE,
        ),
        ParameterSchema(
            name="destinations",
            type="array",
            schema={
                "type": "array",
                "items": PLACE_LIST_ITEMS,
            },
            required=True,
            description=f"Nonempty destination addresses; origins x destinations <= {settings.routes_max_matrix_elements}. Example: ['Marseille', 'Nice']. "
            + CHAIN_A_PLACE,
            semantic_type="physical_address",
            semantic_role=PLACE,
        ),
        ParameterSchema(
            name="travel_mode",
            type="string",
            required=False,
            description="Travel mode: DRIVE, WALK, BICYCLE, TRANSIT. Default: DRIVE.",
            semantic_type="travel_mode",
        ),
        ParameterSchema(
            name="departure_time",
            type="string",
            required=False,
            description="Departure time in ISO 8601 for traffic prediction.",
            semantic_type="datetime",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="matrix",
            type="array",
            description="2D matrix of route data [origin_idx][dest_idx]",
            semantic_type="route_matrix",
        ),
        OutputFieldSchema(
            path="matrix[][].distance_km",
            type="number",
            description="Distance in km",
            semantic_type="distance",
        ),
        OutputFieldSchema(
            path="matrix[][].duration_minutes",
            type="integer",
            description="Duration in minutes",
            semantic_type="duration_minutes",
        ),
        OutputFieldSchema(
            path="matrix[][].duration_formatted",
            type="string",
            description="Human-readable duration",
            semantic_type="formatted_time",
        ),
        OutputFieldSchema(
            path="matrix[][].condition",
            type="string",
            description="Route condition (OK, ROUTE_NOT_FOUND)",
            semantic_type="route_condition",
        ),
        OutputFieldSchema(
            path="origins",
            type="array",
            description="Origin list (for reference)",
            semantic_type="physical_address",
        ),
        OutputFieldSchema(
            path="origins[]",
            type="string",
            description="One origin, as given",
            semantic_type="physical_address",
        ),
        OutputFieldSchema(
            path="destinations",
            type="array",
            description="Destination list (for reference)",
            semantic_type="physical_address",
        ),
        OutputFieldSchema(
            path="destinations[]",
            type="string",
            description="One destination, as given",
            semantic_type="physical_address",
        ),
        OutputFieldSchema(
            path="optimal_order",
            type="array",
            nullable=True,
            description="Optimal destination order (indices) if single origin",
            semantic_type="optimal_order",
        ),
        OutputFieldSchema(
            path="travel_mode",
            type="string",
            description="Travel mode used",
            semantic_type="travel_mode",
        ),
    ],
    cost=CostProfile(
        est_tokens_in=200, est_tokens_out=800, est_cost_usd=0.010, est_latency_ms=1200
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        hitl_required=False,
        data_classification="PUBLIC",
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="routes",
    reference_examples=[
        "matrix[0][0].distance_km",
        "matrix[0][0].duration_formatted",
        "optimal_order",
        "origins",
        "destinations",
    ],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="📊", i18n_key="get_route_matrix", visible=True, category="tool"),
    initiative_eligible=False,  # Complex multi-point tool, not suitable for quick proactive check
)


__all__ = [
    "get_route_catalogue_manifest",
    "get_route_matrix_catalogue_manifest",
]
