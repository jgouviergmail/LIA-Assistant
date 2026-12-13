"""
Catalogue manifest of the browser agent's one door: ``browser_task_tool``.

The planner discovers and selects browsing through this manifest alone. The page tools
(navigate, click, fill...) are the browser agent's own loop (``browser_page_tools``): they
need the session the task holds, so nothing outside a task may call them and they carry
no catalogue entry (ADR-059).

Phase: evolution F7 — Browser Control (Playwright)
Pattern: domains/agents/wikipedia/catalogue_manifests.py
"""

from __future__ import annotations

from typing import Final

from src.core.constants import BROWSER_EXCLUSIVE_SCOPE
from src.domains.agents.registry.catalogue import (
    REASON_USER_VISIBLE_CONTROL,
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)

# ============================================================================
# Browser Task Tool (the one door — autonomous multi-step browsing)
# ============================================================================

#: What a browsing task does, then what whoever writes one must know of it (ADR-059
#: amendment (l)). The planner reads it here, the ReAct loop binds it on the tool: one wording.
#: The FIRST line is the summary the semantic selector embeds (``_extract_semantic_description``),
#: kept word for word so choosing the browser is unchanged. The lines after it publish what the
#: browser enforces (ADR-184): told nothing, the loop guarded the person on its own and wrote a
#: booking as « stop before confirming, do not sign in » (production, 2026-12-11).
BROWSER_TASK_DESCRIPTION: Final = (
    "Execute a complete browsing task autonomously: navigate to a website, "
    "search for content, click elements, fill forms, and extract results. "
    "The browser agent handles multi-step interaction internally. "
    "Use for ANY task requiring web interaction beyond simple page fetching.\n"
    "Write the task as the person asked it, the act included (a booking, an order, a message, "
    "a sign-up), with only the limits they set: the browser holds every act that carries "
    "something of the person (a way to reach or name them, or their account on the site) and "
    "asks them before it happens, or refuses it when nobody can be asked. At a sign-in it uses "
    "the login the person kept in their vault for that site, once they allow it, or leaves the "
    "sign-in to them.\n"
    "Examples: \"Search the shop's website for white running shoes in size 42 and list the "
    'prices"; "On the restaurant\'s website, book a table for two on <the date, ISO 8601> '
    'at 20:00".'
)

#: The task's one parameter, in the same words for the planner and the loop.
BROWSER_TASK_PARAMETER_DESCRIPTION: Final = (
    "The browsing task in natural language, as the person asked it, the act included"
)

browser_task_catalogue_manifest = ToolManifest(
    name="browser_task_tool",
    mutation_policy="reversible",
    mutation_policy_reason=REASON_USER_VISIBLE_CONTROL,
    # ADR-256: the description says it clicks elements and FILLS FORMS on
    # third-party sites. Ambiguity resolves to the guarded side for whatever reads
    # a category (the admission net, the bulk threshold). Its EFFECT is another
    # fact, declared in `EFFECT_DECIDED_INSIDE`: unknown at plan time — a task
    # reads or acts as it goes, and asks inside before any act that commits the
    # person (ADR-059 amendment (k)).
    tool_category="update",
    agent="browser_agent",
    description=BROWSER_TASK_DESCRIPTION,
    semantic_keywords=[
        "browse website",
        "go to website",
        "search on website",
        "navigate to URL",
        "visit page",
        "open browser",
        "interact with website",
        "fill form on website",
        "click on website",
        "find on website",
        "search for products",
        "check prices on website",
        "look up on site",
    ],
    parameters=[
        ParameterSchema(
            name="task",
            type="string",
            description=BROWSER_TASK_PARAMETER_DESCRIPTION,
            required=True,
            semantic_type="Text",
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="content",
            type="string",
            description="Extracted content from the browsing session (text, data, results)",
            semantic_type="Text",
        ),
    ],
    cost=CostProfile(
        est_tokens_in=500,
        est_tokens_out=5000,
        est_cost_usd=0.02,
        est_latency_ms=15000,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        hitl_required=False,
        data_classification="PUBLIC",
    ),
    context_key="browsers",
    version="1.0.0",
    maintainer="Team AI",
    display=DisplayMetadata(
        emoji="🌐",
        i18n_key="browser.navigate",
        visible=True,
        category="tool",
    ),
    initiative_eligible=False,  # Browser automation tool, not enrichment data
    # One browser session per conversation: two tasks never drive its page at once.
    exclusive_scope=BROWSER_EXCLUSIVE_SCOPE,
)
