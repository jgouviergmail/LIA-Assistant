"""
Catalogue manifests for Google Tasks tools.
Optimized for orchestration efficiency.

Architecture Simplification (2026-01):
- get_tasks_tool replaces list_tasks_tool + get_task_details_tool
- Always returns full task content (notes, timestamps)
- Supports filter mode (list) OR ID mode (direct fetch)
"""

from src.core.config import settings
from src.core.constants import (
    GOOGLE_TASKS_SCOPES,
    TASKS_TOOL_DEFAULT_LIMIT,
)
from src.domains.agents.registry.catalogue import (
    REASON_REOPENED_BY_AN_UPDATE,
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
    BEHAVIOUR_SWITCH,
    EXACT_COUNT,
    OUTCOME_FLAG,
    RESULT_BOUND,
    RESULT_COLLECTION,
)
from src.domains.agents.tasks.parameter_descriptions import (
    TASK_CLEAR_DUE_DESCRIPTION,
    TASK_CLEAR_REMINDER_DESCRIPTION,
    TASK_CLEAR_REPEAT_DESCRIPTION,
    TASK_IMPORTANCE_DESCRIPTION,
    TASK_LIST_GET_DESCRIPTION,
    TASK_LIST_NEW_DESCRIPTION,
    TASK_LIST_OF_TASK_DESCRIPTION,
    TASK_REMINDER_DESCRIPTION,
    TASK_REPEAT_DESCRIPTION,
    TASK_STEPS_DESCRIPTION,
)

#: What To Do keeps beyond a title, notes and a day, on a new task and on a change.
_DETAIL_PARAMETERS = [
    ParameterSchema(
        name="importance",
        type="string",
        required=False,
        description=TASK_IMPORTANCE_DESCRIPTION,
        semantic_disposition=SemanticDisposition(
            "control", "How much the task matters, in To Do's own vocabulary"
        ),
    ),
    # An instant, like the task's due date: the same type for the same kind of value.
    ParameterSchema(
        name="reminder",
        type="string",
        required=False,
        description=TASK_REMINDER_DESCRIPTION,
        semantic_type="datetime",
    ),
    ParameterSchema(
        name="repeat",
        type="string",
        required=False,
        description=TASK_REPEAT_DESCRIPTION,
        semantic_disposition=SemanticDisposition(
            "control", "How To Do repeats the task from its due date"
        ),
    ),
]

# ============================================================================
# 1. GET TASKS (Unified - replaces list + details)
# ============================================================================
_get_tasks_desc = (
    "**Tool: get_tasks_tool** - Get tasks with full details.\n"
    "\n"
    "**USAGE**:\n"
    "- List all: omit parameters (returns the pending tasks of EVERY list; each task "
    "carries its own list in `tasklist_id` and `taskListName`)\n"
    "- One list only: `task_list_id` = that list's id or name\n"
    "- Fetch by ID (from $steps or CONTEXT only): use `task_id` or `task_ids`\n"
    "- Filter by status: use `only_completed` or `show_completed`\n"
    "\n"
    "**SEARCHABLE FIELDS**: NONE - Google Tasks API has no text search.\n"
    "- All filtering (by title, notes, due date): Response LLM filters results\n"
    "- Always retrieves all tasks, LLM filters based on user criteria\n"
    "\n"
    "**COMMON USE CASES**:\n"
    "- 'my tasks' → list mode (no params)\n"
    "- 'show my todo list' → list mode\n"
    "- 'details of this task' → task_id=ID from $steps or CONTEXT\n"
    "- 'completed tasks' → only_completed=True\n"
    "- 'tasks about project X' → list mode, Response LLM filters by title/notes\n"
    "\n"
    "**Filtering**: Default=PENDING only. Use filters to see COMPLETED.\n"
    "**RETURNS**: Full task info (title, notes, due date, timestamps)."
)

get_tasks_catalogue_manifest = ToolManifest(
    name="get_tasks_tool",
    tool_category="search",
    agent="task_agent",
    description=_get_tasks_desc,
    # Discriminant phrases - Task management operations
    semantic_keywords=[
        # Task listing from task manager
        "show my todo list from Google Tasks",
        "list pending tasks in my task manager",
        "what tasks do I need to complete",
        "display my to-do items from Tasks",
        # Task status and details
        "show task due date and notes",
        "get details of specific task item",
        "when is my task due in Tasks app",
        "check task completion status",
        # Task filtering
        "show completed tasks from task list",
        "unfinished items in my todo manager",
        "tasks by due date from Google Tasks",
    ],
    parameters=[
        # ID mode parameters
        ParameterSchema(
            name="task_id",
            type="string",
            required=False,
            description="Single task ID for direct fetch.",
            semantic_type="task_id",
        ),
        ParameterSchema(
            name="task_ids",
            schema={"type": "array", "items": {"type": "string", "x-semantic-type": "task_id"}},
            type="array",
            required=False,
            description="Multiple task IDs for batch fetch.",
            semantic_type="task_id",
        ),
        # Filter parameters
        ParameterSchema(
            name="only_completed",
            type="boolean",
            required=False,
            description="Filter: Finished only",
            semantic_type="only_completed_filter",
        ),
        ParameterSchema(
            name="show_completed",
            type="boolean",
            required=False,
            description="Filter: All (Pending + Finished)",
            semantic_type="show_completed_filter",
        ),
        # Common options
        ParameterSchema(
            name="task_list_id",
            type="string",
            required=False,
            description=TASK_LIST_GET_DESCRIPTION,
            semantic_type="task_list_id",
        ),
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description=f"Max (def: {TASKS_TOOL_DEFAULT_LIMIT}, max: {settings.tasks_tool_default_max_results})",
            constraints=[
                ParameterConstraint(kind="maximum", value=settings.tasks_tool_default_max_results)
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        # Full task outputs (merged from list + details)
        OutputFieldSchema(
            path="tasks",
            type="array",
            description="List of tasks with full details",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="tasks[].id", type="string", description="Task ID", semantic_type="task_id"
        ),
        OutputFieldSchema(
            path="tasks[].title", type="string", description="Title", semantic_type="Text"
        ),
        OutputFieldSchema(
            path="tasks[].status", type="string", description="Status", semantic_type="task_status"
        ),
        OutputFieldSchema(
            path="tasks[].due",
            type="string",
            nullable=True,
            description="Due date",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="tasks[].notes",
            type="string",
            nullable=True,
            description="Notes",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="tasks[].tasklist_id",
            type="string",
            description="The task's own list: pass it as task_list_id to act on the task",
            semantic_type="task_list_id",
        ),
        OutputFieldSchema(
            path="tasks[].taskListName",
            type="string",
            nullable=True,
            description="That list's name",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="tasks[].updated",
            type="string",
            description="Last updated",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="tasks[].self_link",
            type="string",
            nullable=True,
            description="Link",
            semantic_type="URL",
        ),
        OutputFieldSchema(
            path="count", type="integer", description="Count", semantic_disposition=EXACT_COUNT
        ),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=500, est_cost_usd=0.001, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_TASKS_SCOPES, hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key="tasks",
    # context_save_mode set dynamically by tool (LIST for search, DETAILS for ID fetch)
    reference_examples=["tasks[0].id", "tasks[0].title", "tasks[0].notes", "count"],
    version="2.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="✓", i18n_key="get_tasks", visible=True, category="tool"),
)


# ============================================================================
# 2. CREATE TASK
# ============================================================================
_create_desc = (
    "**Tool: create_task_tool** - Create new task. **REQUIRES HITL**.\n"
    "**Dates**: Use ISO 8601 (YYYY-MM-DD).\n"
    "**List**: the person's default list, unless `task_list_id` names another one "
    "(its id or its name)."
)

create_task_catalogue_manifest = ToolManifest(
    name="create_task_tool",
    result_class="Task",
    tool_category="create",
    mutation_policy="draft",
    agent="task_agent",
    description=_create_desc,
    # Discriminant phrases - Task creation
    semantic_keywords=[
        "create new task in my Google Tasks",
        "add item to my todo list manager",
        "put something on my task list",
        "add to-do with due date in Tasks",
        "schedule new task to complete later",
    ],
    parameters=[
        ParameterSchema(
            name="title",
            type="string",
            required=True,
            description="Title",
            constraints=[ParameterConstraint(kind="min_length", value=1)],
            semantic_type="Text",
        ),
        ParameterSchema(
            name="due",
            type="string",
            required=False,
            description="Due date (ISO)",
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="notes",
            type="string",
            required=False,
            description="Description",
            semantic_type="Text",
        ),
        *_DETAIL_PARAMETERS,
        ParameterSchema(
            name="steps",
            type="array",
            required=False,
            description=TASK_STEPS_DESCRIPTION,
            schema={
                "type": "array",
                "items": {
                    "type": "string",
                    "x-semantic-disposition": {
                        "category": "description",
                        "reason": "Checklist step text authored for this task, not an entity reference",
                    },
                },
            },
            semantic_disposition=SemanticDisposition(
                "description", "The checklist the task starts with, as the person words it"
            ),
        ),
        ParameterSchema(
            name="task_list_id",
            type="string",
            required=False,
            description=TASK_LIST_NEW_DESCRIPTION,
            semantic_type="task_list_id",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="task_id", type="string", description="Created ID", semantic_type="task_id"
        ),
        OutputFieldSchema(path="title", type="string", description="Title", semantic_type="Text"),
        OutputFieldSchema(
            path="due",
            type="string",
            nullable=True,
            description="Due date",
            semantic_type="datetime",
        ),
        OutputFieldSchema(path="self_link", type="string", description="Link", semantic_type="URL"),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=100, est_cost_usd=0.005, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_TASKS_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before creation)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    reference_examples=["task_id", "title"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="➕", i18n_key="create_task", visible=True, category="tool"),
)

# ============================================================================
# 3. COMPLETE TASK
# ============================================================================
# Reversible, so it runs at once: no draft, no confirmation (ADR-263); its row in
# the action register names the task (ADR-367). « REQUIRES HITL » was false, and
# the planner read it.
_complete_desc = (
    "**Tool: complete_task_tool** - Mark a task as completed. Runs at once, "
    "without confirmation: updating the task reopens it."
)

complete_task_catalogue_manifest = ToolManifest(
    name="complete_task_tool",
    result_class="Task",
    mutation_policy="reversible",
    mutation_policy_reason=REASON_REOPENED_BY_AN_UPDATE,
    agent="task_agent",
    description=_complete_desc,
    # Discriminant phrases - Task completion
    semantic_keywords=[
        "mark task as completed in Google Tasks",
        "check off item from todo list",
        "finish task and mark it done",
        "complete to-do item in task manager",
    ],
    parameters=[
        ParameterSchema(
            name="task_id",
            type="string",
            required=True,
            description="Task ID",
            semantic_type="task_id",
        ),
        ParameterSchema(
            name="task_list_id",
            type="string",
            required=False,
            description=TASK_LIST_OF_TASK_DESCRIPTION,
            semantic_type="task_list_id",
        ),
    ],
    outputs=[
        OutputFieldSchema(path="task_id", type="string", description="ID", semantic_type="task_id"),
        OutputFieldSchema(
            path="status", type="string", description="New status", semantic_type="task_status"
        ),
        OutputFieldSchema(path="title", type="string", description="Title", semantic_type="Text"),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=80, est_cost_usd=0.003, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_TASKS_SCOPES,
        # hitl_required=False: completing is reversible (an update reopens the
        # task), so nothing is confirmed — there is no draft and no preview.
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    reference_examples=["task_id", "status"],
    # Declared explicitly: "complete" is no CRUD verb, so category inference
    # defaulted to "readonly" — yet this calls client.complete_task() and
    # changes task state. Left inferred, it was eligible for proactive
    # execution by the initiative node. Mirrors update_task_tool.
    tool_category="update",
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="✅", i18n_key="complete_task", visible=True, category="tool"),
)

# ============================================================================
# 4. UPDATE TASK
# ============================================================================
_update_desc = (
    "**Tool: update_task_tool** - Modify task details. **REQUIRES HITL**.\n"
    "Only provided fields are updated."
)

update_task_catalogue_manifest = ToolManifest(
    name="update_task_tool",
    result_class="Task",
    tool_category="update",
    mutation_policy="draft",
    agent="task_agent",
    description=_update_desc,
    # Discriminant phrases - Task modification
    semantic_keywords=[
        "update task details in Google Tasks",
        "change due date of todo item",
        "edit task notes or title",
        "reschedule task to different date",
        "modify to-do item in task manager",
    ],
    parameters=[
        ParameterSchema(
            name="task_id",
            type="string",
            required=True,
            description="Task ID",
            semantic_type="task_id",
        ),
        ParameterSchema(
            name="title",
            type="string",
            required=False,
            description="New title",
            semantic_type="Text",
        ),
        ParameterSchema(
            name="notes",
            type="string",
            required=False,
            description="New notes",
            semantic_type="Text",
        ),
        ParameterSchema(
            name="due",
            type="string",
            required=False,
            description="New due date",
            semantic_type="datetime",
        ),
        ParameterSchema(
            name="clear_due",
            type="boolean",
            required=False,
            description=TASK_CLEAR_DUE_DESCRIPTION,
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="status",
            type="string",
            required=False,
            description="'needsAction' or 'completed'",
            semantic_type="task_status",
        ),
        *_DETAIL_PARAMETERS,
        ParameterSchema(
            name="clear_reminder",
            type="boolean",
            required=False,
            description=TASK_CLEAR_REMINDER_DESCRIPTION,
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="clear_repeat",
            type="boolean",
            required=False,
            description=TASK_CLEAR_REPEAT_DESCRIPTION,
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        ParameterSchema(
            name="task_list_id",
            type="string",
            required=False,
            description=TASK_LIST_OF_TASK_DESCRIPTION,
            semantic_type="task_list_id",
        ),
    ],
    outputs=[
        OutputFieldSchema(path="task_id", type="string", description="ID", semantic_type="task_id"),
        OutputFieldSchema(path="title", type="string", description="Title", semantic_type="Text"),
        OutputFieldSchema(
            path="status", type="string", description="Status", semantic_type="task_status"
        ),
        OutputFieldSchema(
            path="due", type="string", nullable=True, description="Due", semantic_type="datetime"
        ),
        OutputFieldSchema(
            path="notes", type="string", nullable=True, description="Notes", semantic_type="Text"
        ),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=100, est_cost_usd=0.005, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_TASKS_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before modification)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    reference_examples=["task_id", "title"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="✏️", i18n_key="update_task", visible=True, category="tool"),
)

# ============================================================================
# 5. DELETE TASK
# ============================================================================
_delete_desc = "**Tool: delete_task_tool** - Delete task. **REQUIRES HITL**. Irreversible."

delete_task_catalogue_manifest = ToolManifest(
    name="delete_task_tool",
    result_class="Task",
    tool_category="delete",
    mutation_policy="draft",
    agent="task_agent",
    description=_delete_desc,
    # Discriminant phrases - Task deletion
    semantic_keywords=[
        "delete task from Google Tasks permanently",
        "remove item from todo list manager",
        "cancel task and remove from list",
    ],
    parameters=[
        ParameterSchema(
            name="task_id",
            type="string",
            required=True,
            description="ID to delete",
            semantic_type="task_id",
        ),
        ParameterSchema(
            name="task_list_id",
            type="string",
            required=False,
            description=TASK_LIST_OF_TASK_DESCRIPTION,
            semantic_type="task_list_id",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="success", type="boolean", description="Success", semantic_disposition=OUTCOME_FLAG
        ),
        OutputFieldSchema(
            path="task_id", type="string", description="Deleted ID", semantic_type="task_id"
        ),
        OutputFieldSchema(path="message", type="string", description="Msg", semantic_type="Text"),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=50, est_cost_usd=0.003, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_TASKS_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before deletion)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    reference_examples=["success", "task_id"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🗑️", i18n_key="delete_task", visible=True, category="tool"),
)

# ============================================================================
# 6. LIST TASK LISTS
# ============================================================================
_lists_desc = (
    "**Tool: list_task_lists_tool** - List the account's task lists: each one's id and "
    "name, and which is the default (`is_default`: where a new task goes when no list "
    "is named). Any other tool takes a list by its id or by its name."
)

list_task_lists_catalogue_manifest = ToolManifest(
    name="list_task_lists_tool",
    tool_category="search",
    agent="task_agent",
    description=_lists_desc,
    # Discriminant phrases - Task list containers
    semantic_keywords=[
        "show all my task lists in Google Tasks",
        "list available todo list containers",
        "which task lists do I have",
    ],
    parameters=[
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description=f"Max (def: {TASKS_TOOL_DEFAULT_LIMIT}, max: {settings.tasks_tool_default_max_results})",
            constraints=[
                ParameterConstraint(kind="maximum", value=settings.tasks_tool_default_max_results)
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    # Registry-backed under `context_key="tasks"`: the lists are grouped there,
    # NOT under a top-level `task_lists`. The manifest advertised a collection
    # name the execution never produces.
    outputs=[
        OutputFieldSchema(
            path="tasks",
            type="array",
            description="Task lists",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="tasks[].id",
            type="string",
            description="ID",
            semantic_type="task_list_id",
        ),
        OutputFieldSchema(
            path="tasks[].title", type="string", description="Title", semantic_type="Text"
        ),
    ],
    cost=CostProfile(est_tokens_in=50, est_tokens_out=150, est_cost_usd=0.001, est_latency_ms=300),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_TASKS_SCOPES, hitl_required=False, data_classification="CONFIDENTIAL"
    ),
    context_key="tasks",
    reference_examples=["tasks[0].id", "tasks[0].title"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="📚", i18n_key="list_task_lists", visible=True, category="tool"),
    initiative_eligible=False,  # Structural listing tool, not user data enrichment
)

__all__ = [
    # Unified tool (v2.0 - replaces list + details)
    "get_tasks_catalogue_manifest",
    # Action tools
    "create_task_catalogue_manifest",
    "update_task_catalogue_manifest",
    "delete_task_catalogue_manifest",
    "complete_task_catalogue_manifest",
    # Metadata tools (list containers, not items)
    "list_task_lists_catalogue_manifest",
]
