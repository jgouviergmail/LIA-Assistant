"""Catalogue manifests of the operations tools (the Claude CLI on a host, ADR-408).

Two tools, declared for what each is: ``claude_server_inspect_tool`` reads and
asks nothing; ``claude_server_act_tool`` proposes exact commands and runs them
only once the administrator confirmed (``mutation_policy="draft"``).

The bounds on ``task`` and ``commands`` are published from the constants the
tools enforce (ADR-184): what the model reads is what is refused.
"""

from src.core.constants import (
    DEVOPS_ACT_COMMANDS_MAX,
    DEVOPS_COMMAND_MAX_CHARS,
    DEVOPS_TASK_MAX_CHARS,
)
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition

_TASK_BOUNDS = [
    ParameterConstraint(kind="min_length", value=1),
    ParameterConstraint(kind="max_length", value=DEVOPS_TASK_MAX_CHARS),
]

_SERVER_PARAMETER = ParameterSchema(
    name="server",
    type="string",
    required=False,
    description="Declared server name. Leave empty to use the default (first declared) server.",
    semantic_disposition=SemanticDisposition("control", "One of the declared servers, by its name"),
)

_SESSION_OUTPUT = OutputFieldSchema(
    path="session_id",
    type="string",
    description="Claude CLI session id, to continue this work in a later call",
    semantic_type="devops_session_id",
    nullable=True,
)

_SERVER_OUTPUT = OutputFieldSchema(
    path="server",
    type="string",
    description="The server the run was on",
    nullable=True,
    semantic_disposition=SemanticDisposition("description", "The server the task ran on"),
)

_PERMISSIONS = PermissionProfile(
    required_scopes=[],
    allowed_roles=[],  # Administrators only: the tool checks it, and the turn catalogue withholds it
    hitl_required=False,
    data_classification="RESTRICTED",
)

_COST = CostProfile(
    est_tokens_in=500,
    est_tokens_out=2000,
    est_cost_usd=0.0,  # Runs on the CLI's own credential, outside LIA's providers
    est_latency_ms=30000,
)

claude_server_inspect_catalogue_manifest = ToolManifest(
    name="claude_server_inspect_tool",
    mutation_policy="read",
    agent="devops_agent",
    result_class="DevopsSession",
    description=(
        "**Tool: claude_server_inspect_tool** - Inspect a declared server through Claude Code "
        "CLI, which runs read commands there and reports.\n"
        "**Use for**: reading and analysing any brick of the instance — container state and "
        "logs, errors, health, disk, memory, load, metrics, configuration, the database, why "
        "something failed.\n"
        "**Runs at once**, with no confirmation: it reads anything, credentials included, the "
        "database through its reader role. A command that would change the server is refused "
        "there and comes back on its card for the administrator's approval; one that removes "
        "or destroys anything never runs.\n"
        "**Output**: the CLI's report, the commands it ran, the commands waiting on their card, "
        "and a `session_id` to continue."
    ),
    parameters=[
        ParameterSchema(
            name="task",
            type="string",
            required=True,
            description=(
                "What to find out on the server, in plain words. Be specific: 'Check the last "
                "hour of lia-api-prod logs for errors' is better than 'check logs'."
            ),
            constraints=_TASK_BOUNDS,
            semantic_type="Text",
        ),
        _SERVER_PARAMETER,
        ParameterSchema(
            name="resume_session",
            type="string",
            required=False,
            semantic_type="devops_session_id",
            description=(
                "`session_id` of a previous operations result, to continue that investigation "
                "with what the CLI already found."
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="report",
            type="string",
            description="The CLI's report (a window of it when it is long: see report_window)",
            semantic_type="Text",
            nullable=True,
        ),
        _SERVER_OUTPUT,
        _SESSION_OUTPUT,
    ],
    cost=_COST,
    permissions=_PERMISSIONS,
    semantic_keywords=[
        "devops check docker container logs",
        "devops inspect docker container status",
        "devops server health check disk memory cpu",
        "devops diagnose production server issue",
        "devops analyze docker error logs stderr",
        "devops verify production is working",
        "devops read metrics alerts prometheus",
    ],
    tool_category="readonly",
    version="2.0.0",
    maintainer="Team AI",
    display=DisplayMetadata(
        emoji="🖥️",
        i18n_key="claude_server_task",
        visible=True,
        category="tool",
    ),
    initiative_eligible=False,  # Infrastructure tool, not enrichment data
)

claude_server_act_catalogue_manifest = ToolManifest(
    name="claude_server_act_tool",
    mutation_policy="draft",
    agent="devops_agent",
    result_class="DevopsSession",
    description=(
        "**Tool: claude_server_act_tool** - Propose shell commands that CHANGE a declared "
        "server: restart, stop or start a container, clean up, reboot the host.\n"
        "**Runs nothing by itself**: it shows the administrator each exact command, and they "
        "run — those strings and no other — once the administrator confirmed.\n"
        "**Use for**: an action the administrator asked for, or the commands an inspection "
        "could not put on its card (`to_propose_again`, or more than one card holds): pass "
        "them unchanged, with its `session_id`.\n"
        "**Never accepted**: removing or destroying anything — files, containers, images, "
        "volumes, networks, packages, rows, backups — and changing access. The tool says which "
        "rule refused a command.\n"
        "**Output** after approval: the CLI's report of what it ran and verified."
    ),
    parameters=[
        ParameterSchema(
            name="commands",
            type="array",
            required=True,
            description=(
                f"The exact shell commands to run, in order: 1 to {DEVOPS_ACT_COMMANDS_MAX}, "
                f"each at most {DEVOPS_COMMAND_MAX_CHARS} characters. One action per command, "
                "written plainly on ONE line: full container names, no shell variable, no line "
                "break (a script is given as its commands, one per entry)."
            ),
            schema={
                "type": "array",
                "items": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": DEVOPS_COMMAND_MAX_CHARS,
                    "x-semantic-type": "Text",
                },
                "minItems": 1,
                "maxItems": DEVOPS_ACT_COMMANDS_MAX,
            },
            semantic_type="Text",
        ),
        ParameterSchema(
            name="task",
            type="string",
            required=True,
            description="What the administrator wants from these commands, in plain words.",
            constraints=_TASK_BOUNDS,
            semantic_type="Text",
        ),
        _SERVER_PARAMETER,
        ParameterSchema(
            name="resume_session",
            type="string",
            required=False,
            semantic_type="devops_session_id",
            description="`session_id` of the inspection these commands come from, to continue it.",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="output",
            type="string",
            description="What came back after approval: the CLI's report of what it ran",
            semantic_type="Text",
            nullable=True,
        ),
        _SERVER_OUTPUT,
        _SESSION_OUTPUT,
    ],
    cost=_COST,
    permissions=_PERMISSIONS,
    semantic_keywords=[
        "devops restart docker service container",
        "devops stop start docker container",
        "devops reboot server host",
        "devops clean docker build cache",
        "devops run approved command on server",
        "devops fix production service",
    ],
    tool_category="readonly",
    version="1.0.0",
    maintainer="Team AI",
    display=DisplayMetadata(
        emoji="🖥️",
        i18n_key="claude_server_task",
        visible=True,
        category="tool",
    ),
    initiative_eligible=False,  # Infrastructure tool, not enrichment data
)
