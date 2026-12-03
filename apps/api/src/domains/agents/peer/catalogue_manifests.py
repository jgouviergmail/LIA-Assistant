"""Catalogue manifests for Peers tools (peers program, Lot 6).

User-to-user connections from chat: relay a message assistant-to-assistant
(direct, explicitly requested), list connections, and read what a connected peer
chose to share (calendar availability, task titles — spec A1). Internal
tools (no OAuth on the caller side — the peer's connectors are resolved
server-side under the execution-time share check).
"""

from datetime import UTC, datetime

from src.core.config import settings
from src.domains.agents.registry.catalogue import (
    AgentManifest,
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    OUTCOME_FLAG,
    RESULT_COLLECTION,
)

PEER_AGENT_MANIFEST = AgentManifest(
    name="peer_agent",
    description=(
        "Agent specialized in connections with OTHER USERS of this LIA "
        "instance: relay a message to a connected user through their own "
        "assistant ('tell Marie that…', 'ask Paul how things are going'), "
        "list who the user is connected to, check a connected user's "
        "availability or shared tasks. A requested send is queued directly; "
        "delivery is asynchronous. NOT for the user's own contacts/emails (use contact/email)."
    ),
    tools=[
        "send_peer_message_tool",
        "list_peer_connections_tool",
        "get_peer_availability_tool",
        "get_peer_tasks_tool",
    ],
    max_parallel_runs=1,
    default_timeout_ms=settings.default_tool_timeout_ms,
    display=DisplayMetadata(
        emoji="🤝",
        i18n_key="peer_agent",
        visible=True,
        category="agent",
    ),
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


send_peer_message_catalogue_manifest = ToolManifest(
    name="send_peer_message_tool",
    mutation_policy="direct",
    mutation_policy_reason=(
        "The user requested direct messaging to accepted peers without a second confirmation; "
        "the effect gate requires identified execution and a durable claim before admission."
    ),
    initiative_eligible=False,
    agent="peer_agent",
    description=(
        "Relays a message to a CONNECTED user of this instance: their own "
        "assistant will convey it in its own voice and language, naming the "
        "sender. The requested message is queued directly, without a confirmation card. "
        "A queue receipt is not proof of delivery. Use when the user asks to tell/ask something "
        "to a person they are connected with ('pass a message to…', 'tell…', "
        "'ask…'). ALSO the way to REPLY to a relayed message: "
        "relays are stateless (no message_id/thread) — a reply is simply a "
        "new relayed message. recipient_name accepts a first name when it "
        "designates one connection (accent- and case-insensitive); several "
        "matches are answered with the candidates to ask about. Keep `message` "
        "in the USER'S OWN LANGUAGE (never "
        "translate) and phrase it as ADDRESSED TO the recipient (direct "
        "address): 'ask X how they are' → message='how are you?'. "
        "SELF-CONTAINED single step: recipient_name resolves among the "
        "user's CONNECTIONS on this instance — never add a contacts lookup "
        "step before it."
    ),
    parameters=[
        ParameterSchema(
            name="recipient_name",
            type="string",
            required=True,
            description=(
                "Name of the connected user as the user says it: the full name, "
                "or a first name when it designates one connection"
            ),
            constraints=[
                ParameterConstraint(kind="min_length", value=1),
                ParameterConstraint(kind="max_length", value=255),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "A connected person by the name the request gives, resolved by the tool"
            ),
        ),
        ParameterSchema(
            name="message",
            type="string",
            required=True,
            description=(
                "The message to relay, in the user's own LANGUAGE (never "
                "translate), phrased as addressed TO the recipient (direct "
                "address: 'ask X how they are' → 'how are you?') — the "
                "recipient's assistant conveys its intent, never verbatim."
            ),
            constraints=[
                ParameterConstraint(kind="min_length", value=1),
                # The bound the tool enforces (settings-driven, ADR-184: an
                # enforced bound must be published to whoever produces the
                # value) — never hardcode it here or the planner/validator
                # trust a stale limit after a .env change.
                ParameterConstraint(kind="max_length", value=settings.peers_message_max_chars),
            ],
            semantic_type="Text",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="success",
            type="boolean",
            description="Whether the message was admitted to the delivery queue",
            semantic_disposition=OUTCOME_FLAG,
        ),
        OutputFieldSchema(
            path="message",
            type="string",
            description="Queue admission or refusal, never an assertion of delivery",
            semantic_type="Text",
        ),
    ],
    cost=CostProfile(
        est_tokens_in=60,
        est_tokens_out=50,
        est_cost_usd=0.0001,
        est_latency_ms=150,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        # Direct admission is journaled by the effect gate without a card.
        hitl_required=False,
    ),
    semantic_keywords=[
        "relay a message to a connected user",
        "tell another user something through their assistant",
        "ask a connected person a question for me",
        "send word to my contact on this platform",
        "pass a message along to someone I am connected with",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="💬",
        i18n_key="send_peer_message",
        visible=True,
        category="tool",
    ),
    tool_category="send",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


list_peer_connections_catalogue_manifest = ToolManifest(
    name="list_peer_connections_tool",
    mutation_policy="read",
    agent="peer_agent",
    description=(
        "Lists the user's accepted connections with other users of this "
        "instance: names, since when, what each side shares (calendar, "
        "tasks). Use to answer 'who am I connected to' and before relaying "
        "a message or reading shared data."
    ),
    parameters=[],
    outputs=[
        OutputFieldSchema(
            path="connections",
            type="array",
            description="Connections: name, since, i_share, they_share",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="connections[].name",
            type="string",
            description="Connected person's display name",
            semantic_type="person_name",
        ),
        OutputFieldSchema(
            path="connections[].since",
            type="string",
            nullable=True,
            description="Connection acceptance instant (ISO 8601)",
            semantic_type="datetime",
        ),
    ],
    cost=CostProfile(
        est_tokens_in=30,
        est_tokens_out=100,
        est_cost_usd=0.0001,
        est_latency_ms=100,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "who am I connected with on this platform",
        "list my user connections and what they share",
        "show the people linked to my assistant",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="📇",
        i18n_key="list_peer_connections",
        visible=True,
        category="tool",
    ),
    tool_category="readonly",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


get_peer_availability_catalogue_manifest = ToolManifest(
    name="get_peer_availability_tool",
    mutation_policy="read",
    pipeline_data_channel="message",
    pipeline_data_channel_reason=(
        "The message renders the busy slots in the asking user's timezone; the raw "
        "slots keep the peer's own frame, and both side by side would give the "
        "response model two clocks."
    ),
    agent="peer_agent",
    description=(
        "Reads a CONNECTED user's calendar availability, at the level THEY "
        "chose to share: busy slots only (free/busy), or slots with event "
        "titles. Use for 'is Marie free tomorrow?'. Refuses when "
        "the peer does not share their calendar. SELF-CONTAINED single step: "
        "peer_name resolves against the user's connections — never add a "
        "contacts lookup or a calendar/event read alongside this tool."
    ),
    parameters=[
        ParameterSchema(
            name="peer_name",
            type="string",
            required=True,
            description=(
                "Name of the connected user as the user says it: the full name, "
                "or a first name when it designates one connection"
            ),
            semantic_disposition=SemanticDisposition(
                "control", "A connected person by the name the request gives, resolved by the tool"
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="busy_slots",
            type="array",
            description="Busy slots (start/end, titles only at level details)",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="peer_timezone",
            type="string",
            description=(
                "Peer's IANA timezone. Only for inter-step references — the "
                "returned summary is already in the ASKING user's timezone"
            ),
            semantic_type="timezone",
        ),
    ],
    cost=CostProfile(
        est_tokens_in=40,
        est_tokens_out=150,
        est_cost_usd=0.0001,
        est_latency_ms=800,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "check a connected user's availability",
        "is my contact free tomorrow according to their calendar",
        "when is this connected person busy",
        "look at the shared calendar of a connection",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="🗓",
        i18n_key="get_peer_availability",
        visible=True,
        category="tool",
    ),
    tool_category="readonly",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)


get_peer_tasks_catalogue_manifest = ToolManifest(
    name="get_peer_tasks_tool",
    mutation_policy="read",
    pipeline_data_channel="message",
    pipeline_data_channel_reason=(
        "The message renders the same titles, framed as the peer's shared data; "
        "the block would only repeat them."
    ),
    agent="peer_agent",
    description=(
        "Reads a CONNECTED user's pending task titles, if they share their "
        "tasks. Titles only — never details. Refuses when the peer does not "
        "share their tasks. SELF-CONTAINED single step: peer_name resolves "
        "against the user's connections — never add a contacts or task-list "
        "lookup alongside this tool."
    ),
    parameters=[
        ParameterSchema(
            name="peer_name",
            type="string",
            required=True,
            description=(
                "Name of the connected user as the user says it: the full name, "
                "or a first name when it designates one connection"
            ),
            semantic_disposition=SemanticDisposition(
                "control", "A connected person by the name the request gives, resolved by the tool"
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="task_titles",
            type="array",
            description="Pending task titles shared by the peer",
            semantic_disposition=SemanticDisposition(
                "description", "Titles of the peer's tasks shared with the person"
            ),
        ),
    ],
    cost=CostProfile(
        est_tokens_in=40,
        est_tokens_out=100,
        est_cost_usd=0.0001,
        est_latency_ms=600,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="CONFIDENTIAL",
        hitl_required=False,
    ),
    semantic_keywords=[
        "what tasks does my connected contact have",
        "read the shared todo list of a connection",
        "check a connected user's pending tasks",
    ],
    reference_examples=[],
    display=DisplayMetadata(
        emoji="✅",
        i18n_key="get_peer_tasks",
        visible=True,
        category="tool",
    ),
    tool_category="readonly",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)
