"""
Catalogue manifests for Philips Hue smart lighting tools.

Defines tool and agent manifests for the Smart Planner catalogue.
Semantic keywords are English-only (matching the codebase convention).
"""

from datetime import UTC, datetime

from src.domains.agents.constants import AGENT_HUE, CONTEXT_DOMAIN_HUE
from src.domains.agents.registry.catalogue import (
    REASON_UNDONE_BY_ONE_CALL,
    AgentManifest,
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
    RESULT_COLLECTION,
)

# ============================================================================
# AGENT MANIFEST
# ============================================================================

hue_agent_manifest = AgentManifest(
    name=AGENT_HUE,
    description="Philips Hue smart lighting control agent",
    tools=[
        "list_hue_lights_tool",
        "control_hue_light_tool",
        "list_hue_rooms_tool",
        "control_hue_room_tool",
        "list_hue_scenes_tool",
        "activate_hue_scene_tool",
    ],
    max_parallel_runs=1,
    default_timeout_ms=15000,
    prompt_version="v1",
    owner_team="Team Agents",
    version="1.0.0",
    updated_at=datetime(2026, 3, 20, tzinfo=UTC),
)

# ============================================================================
# SHARED PARAMETERS
# ============================================================================

_LIGHT_NAME_PARAM = ParameterSchema(
    name="light_name_or_id",
    type="string",
    required=True,
    description="Name or ID of the light (e.g., 'Bedroom lamp', 'Living room').",
    semantic_disposition=SemanticDisposition(
        "control", "A Hue light by its name or id, resolved by the tool"
    ),
)

_ROOM_NAME_PARAM = ParameterSchema(
    name="room_name_or_id",
    type="string",
    required=True,
    description="Name or ID of the room or zone (e.g., 'Living room', 'TV corner').",
    semantic_disposition=SemanticDisposition(
        "control", "A Hue room by its name or id, resolved by the tool"
    ),
)

_SCENE_NAME_PARAM = ParameterSchema(
    name="scene_name_or_id",
    type="string",
    required=True,
    description="Name or ID of the scene (e.g., 'Movie', 'Relax', 'Energize').",
    semantic_disposition=SemanticDisposition(
        "control", "A Hue scene by its name or id, resolved by the tool"
    ),
)

_ON_PARAM = ParameterSchema(
    name="on",
    type="boolean",
    required=False,
    description="Turn on (true) or off (false). Leave empty to keep current state.",
    semantic_disposition=BEHAVIOUR_SWITCH,
)

_BRIGHTNESS_PARAM = ParameterSchema(
    name="brightness",
    type="integer",
    required=False,
    description="Brightness 0-100%. Leave empty to keep current.",
    semantic_disposition=SemanticDisposition("control", "Brightness to set, in percent"),
)

_MOTION_PARAM = ParameterSchema(
    name="motion",
    type="boolean",
    required=False,
    description=(
        "True plays the scene in motion, false holds it still. Leave empty to show it as it stands."
    ),
    semantic_disposition=BEHAVIOUR_SWITCH,
)

_COLOR_PARAM = ParameterSchema(
    name="color",
    type="string",
    required=False,
    description="Color name (red, blue, warm_white) or CIE 'x,y'. Leave empty to keep current.",
    semantic_disposition=SemanticDisposition(
        "control", "A colour by name or hex code, read by the tool"
    ),
)

# ============================================================================
# 1. LIST HUE LIGHTS
# ============================================================================

list_hue_lights_catalogue_manifest = ToolManifest(
    name="list_hue_lights_tool",
    tool_category="search",
    agent=AGENT_HUE,
    description=(
        "**Tool: list_hue_lights_tool** - List all Philips Hue lights with state.\n"
        "Returns light names, IDs, on/off, brightness, color, and names those not answering.\n"
        "**Use for**: 'What lights are on?', 'Show my lights', 'List Hue bulbs'."
    ),
    semantic_keywords=[
        "list all smart lights hue",
        "show my lights status",
        "what lights are on",
        "hue bulbs current state",
    ],
    parameters=[],
    outputs=[
        # Referenceable under "hues", NOT "lights": this tool returns its lights
        # as registry items, and the executor exposes registry payloads under
        # meta.domain (CONTEXT_DOMAIN_HUE == "hues"). The sibling rooms/scenes
        # tools post their own structured_data, hence their different keys.
        # A "lights[0].name" reference resolved to nothing (ADR-121: never
        # declare an output without checking the real payload).
        OutputFieldSchema(
            path="hues",
            type="array",
            description="List of lights",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="hues[].light_id",
            type="string",
            description="Light id",
            semantic_type="hue_light_id",
        ),
        OutputFieldSchema(
            path="hues[].name", type="string", description="Light name", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="hues[].is_on",
            type="boolean",
            description="On/off state",
            semantic_disposition=SemanticDisposition(
                "description", "The state the device or service reports after the call"
            ),
        ),
        OutputFieldSchema(
            path="hues[].brightness",
            type="number",
            description="Brightness %",
            semantic_disposition=SemanticDisposition(
                "description", "The state the device or service reports after the call"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=50, est_tokens_out=500, est_cost_usd=0.001, est_latency_ms=300),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key=CONTEXT_DOMAIN_HUE,
    reference_examples=["hues[0].name", "hues[0].is_on", "hues[0].brightness"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="💡", i18n_key="list_hue_lights", visible=True, category="tool"),
    initiative_eligible=False,  # Structural listing tool, not user data enrichment
)

# ============================================================================
# 2. CONTROL HUE LIGHT
# ============================================================================

control_hue_light_catalogue_manifest = ToolManifest(
    name="control_hue_light_tool",
    mutation_policy="reversible",
    mutation_policy_reason=REASON_UNDONE_BY_ONE_CALL,
    agent=AGENT_HUE,
    description=(
        "**Tool: control_hue_light_tool** - Control a specific Hue light.\n"
        "Turn on/off, adjust brightness (0-100%), change color.\n"
        "**Use for**: 'Turn on bedroom light', 'Dim the lamp', 'Set light to blue'."
    ),
    semantic_keywords=[
        "turn on off a specific light",
        "dim light brightness",
        "change light color",
        "control individual hue bulb",
    ],
    parameters=[_LIGHT_NAME_PARAM, _ON_PARAM, _BRIGHTNESS_PARAM, _COLOR_PARAM],
    outputs=[
        OutputFieldSchema(
            path="name", type="string", description="Light name", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="on",
            type="boolean",
            description="New state",
            semantic_disposition=SemanticDisposition(
                "description", "The state the device or service reports after the call"
            ),
        ),
        OutputFieldSchema(
            path="brightness",
            type="number",
            description="New brightness",
            semantic_disposition=SemanticDisposition(
                "description", "The state the device or service reports after the call"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=200, est_cost_usd=0.001, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key=CONTEXT_DOMAIN_HUE,
    reference_examples=["name", "on", "brightness"],
    # Declared explicitly: "control" is no CRUD verb, so category inference
    # defaulted to "readonly" — yet this calls client.update_light() and acts on
    # a PHYSICAL device. Left inferred, the initiative node could switch the
    # user's lights proactively.
    tool_category="update",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="💡", i18n_key="control_hue_light", visible=True, category="tool"
    ),
)

# ============================================================================
# 3. LIST HUE ROOMS
# ============================================================================

list_hue_rooms_catalogue_manifest = ToolManifest(
    name="list_hue_rooms_tool",
    tool_category="search",
    agent=AGENT_HUE,
    description=(
        "**Tool: list_hue_rooms_tool** - List all Philips Hue rooms and zones.\n"
        "Returns their names, IDs, kinds (room or zone) and device counts.\n"
        "**Use for**: 'What rooms do I have?', 'Show my zones'."
    ),
    semantic_keywords=[
        "list hue rooms zones",
        "show my rooms",
        "what rooms are configured",
        "hue room groups",
    ],
    parameters=[],
    outputs=[
        OutputFieldSchema(
            path="rooms",
            type="array",
            description="List of rooms",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="rooms[].name", type="string", description="Room name", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="rooms[].kind",
            type="string",
            description="Room or zone",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the group is a room or a zone"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=50, est_tokens_out=300, est_cost_usd=0.001, est_latency_ms=300),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key=CONTEXT_DOMAIN_HUE,
    reference_examples=["rooms[0].name", "rooms[0].children_count"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🏠", i18n_key="list_hue_rooms", visible=True, category="tool"),
    initiative_eligible=False,  # Structural listing tool, not user data enrichment
)

# ============================================================================
# 4. CONTROL HUE ROOM
# ============================================================================

control_hue_room_catalogue_manifest = ToolManifest(
    name="control_hue_room_tool",
    mutation_policy="reversible",
    mutation_policy_reason=REASON_UNDONE_BY_ONE_CALL,
    agent=AGENT_HUE,
    description=(
        "**Tool: control_hue_room_tool** - Control all lights in a room or a zone.\n"
        "Turn on/off, adjust brightness and set a color for the whole group.\n"
        "**Use for**: 'Turn on living room', 'Dim the bedroom', 'Make the TV corner red'."
    ),
    semantic_keywords=[
        "turn on off all lights in room",
        "control entire room lighting",
        "dim whole room brightness",
        "change color of all lights in a room or zone",
        "room level light control",
    ],
    parameters=[_ROOM_NAME_PARAM, _ON_PARAM, _BRIGHTNESS_PARAM, _COLOR_PARAM],
    outputs=[
        OutputFieldSchema(
            path="name", type="string", description="Room name", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="on",
            type="boolean",
            description="New state",
            semantic_disposition=SemanticDisposition(
                "description", "The state the device or service reports after the call"
            ),
        ),
        OutputFieldSchema(
            path="brightness",
            type="number",
            description="New brightness",
            semantic_disposition=SemanticDisposition(
                "description", "The state the device or service reports after the call"
            ),
        ),
        OutputFieldSchema(
            path="color",
            type="string",
            description="New color",
            semantic_disposition=SemanticDisposition(
                "description", "The state the device or service reports after the call"
            ),
        ),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=200, est_cost_usd=0.001, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key=CONTEXT_DOMAIN_HUE,
    reference_examples=["name", "on", "brightness"],
    # Declared explicitly (see control_hue_light_tool): calls
    # client.control_room() on a PHYSICAL device — never proactively eligible.
    tool_category="update",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🏠", i18n_key="control_hue_room", visible=True, category="tool"),
)

# ============================================================================
# 5. LIST HUE SCENES
# ============================================================================

list_hue_scenes_catalogue_manifest = ToolManifest(
    name="list_hue_scenes_tool",
    tool_category="search",
    agent=AGENT_HUE,
    description=(
        "**Tool: list_hue_scenes_tool** - List available Philips Hue scenes.\n"
        "Returns scene names and IDs.\n"
        "**Use for**: 'What scenes are available?', 'Show my scenes'."
    ),
    semantic_keywords=[
        "list hue scenes ambiances",
        "show available scenes",
        "what scenes do I have",
        "lighting presets moods",
    ],
    parameters=[],
    outputs=[
        OutputFieldSchema(
            path="scenes",
            type="array",
            description="List of scenes",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="scenes[].name", type="string", description="Scene name", semantic_type="Text"
        ),
    ],
    cost=CostProfile(est_tokens_in=50, est_tokens_out=300, est_cost_usd=0.001, est_latency_ms=300),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key=CONTEXT_DOMAIN_HUE,
    reference_examples=["scenes[0].name"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🎬", i18n_key="list_hue_scenes", visible=True, category="tool"),
    initiative_eligible=False,  # Structural listing tool, not user data enrichment
)

# ============================================================================
# 6. ACTIVATE HUE SCENE
# ============================================================================

activate_hue_scene_catalogue_manifest = ToolManifest(
    name="activate_hue_scene_tool",
    mutation_policy="reversible",
    mutation_policy_reason=REASON_UNDONE_BY_ONE_CALL,
    agent=AGENT_HUE,
    description=(
        "**Tool: activate_hue_scene_tool** - Activate a Philips Hue scene.\n"
        "Applies preconfigured lighting settings.\n"
        "**Use for**: 'Activate movie mode', 'Set relax scene', 'Reading light'."
    ),
    semantic_keywords=[
        "activate hue scene ambiance",
        "set scene mode preset",
        "apply lighting mood",
        "movie relax concentrate scene",
    ],
    parameters=[_SCENE_NAME_PARAM, _MOTION_PARAM],
    outputs=[
        OutputFieldSchema(
            path="name", type="string", description="Activated scene name", semantic_type="Text"
        ),
    ],
    cost=CostProfile(est_tokens_in=80, est_tokens_out=150, est_cost_usd=0.001, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=[], hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key=CONTEXT_DOMAIN_HUE,
    reference_examples=["name"],
    # Declared explicitly (see control_hue_light_tool): calls
    # client.activate_scene() on PHYSICAL devices — never proactively eligible.
    tool_category="update",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🎬", i18n_key="activate_hue_scene", visible=True, category="tool"
    ),
)
