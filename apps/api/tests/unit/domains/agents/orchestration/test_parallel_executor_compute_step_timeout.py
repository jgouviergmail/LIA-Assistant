"""Unit tests for `compute_step_timeout` (step_timeouts — executor timeout policy).

Validates the per-tool-family timeout policy in isolation:

- Sub-agent floor/ceiling come from Settings (tunable via `.env`).
- Browser floor/ceiling are dedicated module constants (higher than generic).
- Image / devops use a moderate fixed floor + generic ceiling.
- Regular tools use the generic floor/ceiling.
- High-latency tools enforce `max(planner_request, family_default)` so the
  planner cannot impose a too-short timeout that would kill the loop.
- Regular tools just `min(planner_request or default, ceiling)`.

The helper is intentionally pure (no side effects, no I/O beyond a single
`get_settings()` read) so it can be tested without mocking the parallel
executor's whole context.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest

from src.core.config import get_settings
from src.core.constants import (
    BROWSER_OFFLINE_RUN_GRACE_SECONDS,
    BROWSER_TOOL_TIMEOUT_SECONDS,
    DEFAULT_TOOL_TIMEOUT_SECONDS,
    LLM_RUN_BOUND_MARGIN_SECONDS,
    MAX_BROWSER_TOOL_TIMEOUT_SECONDS,
    MAX_TOOL_TIMEOUT_SECONDS,
)
from src.domains.agents.orchestration.step_timeouts import (
    TOOL_LLM_SLOTS,
    compute_step_timeout,
)
from src.domains.llm_config.constants import LLM_DEFAULTS


@pytest.mark.unit
@pytest.mark.usefixtures("short_slots")
class TestComputeStepTimeoutSubAgent:
    """`delegate_to_sub_agent_tool` uses Settings-tunable floor/ceiling."""

    def test_defaults_to_settings_floor_when_planner_unset(self):
        """No planner request → effective default = settings.subagent_tool_timeout_seconds."""
        expected = get_settings().subagent_tool_timeout_seconds
        assert compute_step_timeout("delegate_to_sub_agent_tool", None) == expected

    def test_planner_request_below_floor_is_raised_to_floor(self):
        """High-latency policy: planner asked 60s → bumped to 180s floor."""
        floor = get_settings().subagent_tool_timeout_seconds
        assert compute_step_timeout("delegate_to_sub_agent_tool", 60.0) == floor

    def test_planner_request_between_floor_and_ceiling_is_kept(self):
        """A planner request strictly between the floor and ceiling is preserved.

        The defaults collapse the interval (floor == ceiling), so this test used
        to skip and the kept-as-is path never ran (audit AC-033). The ceiling is
        now widened locally, relative to the configured floor: the interval
        always exists, and no threshold is hard-coded.
        """
        s = get_settings()
        floor = s.subagent_tool_timeout_seconds
        with patch.object(s, "subagent_tool_max_timeout_seconds", floor * 2):
            midpoint = floor * 1.5
            assert compute_step_timeout("delegate_to_sub_agent_tool", midpoint) == midpoint

    def test_planner_request_above_ceiling_is_capped(self):
        """Planner asked 999s → clamped to settings.subagent_tool_max_timeout_seconds."""
        ceiling = get_settings().subagent_tool_max_timeout_seconds
        assert compute_step_timeout("delegate_to_sub_agent_tool", 999.0) == ceiling


@pytest.mark.unit
@pytest.mark.usefixtures("short_slots")
class TestComputeStepTimeoutSkillActivation:
    """`activate_skill_tool` hosts the ISOLATED runner of a third-party skill
    (ADR-327): a whole nested loop, killed at the generic 30 s three times in
    one dev session (2026-09-30) — the sub-agent family's floor and ceiling."""

    def test_defaults_to_the_sub_agent_floor(self):
        expected = get_settings().subagent_tool_timeout_seconds
        assert compute_step_timeout("activate_skill_tool", None) == expected

    def test_a_short_request_is_raised_to_the_floor(self):
        floor = get_settings().subagent_tool_timeout_seconds
        assert compute_step_timeout("activate_skill_tool", 5.0) == floor

    def test_a_long_request_is_capped_at_the_sub_agent_ceiling(self):
        ceiling = get_settings().subagent_tool_max_timeout_seconds
        assert compute_step_timeout("activate_skill_tool", 99_999.0) == ceiling


@pytest.mark.unit
@pytest.mark.usefixtures("short_slots")
class TestComputeStepTimeoutBrowser:
    """`browser_task_tool` uses the highest dedicated floor/ceiling."""

    def test_defaults_to_browser_floor(self):
        assert compute_step_timeout("browser_task_tool", None) == BROWSER_TOOL_TIMEOUT_SECONDS

    def test_planner_request_below_floor_is_raised(self):
        """Planner asked 60s, browser floor is 300s → 300s."""
        assert compute_step_timeout("browser_task_tool", 60.0) == BROWSER_TOOL_TIMEOUT_SECONDS

    def test_planner_request_above_ceiling_is_capped_to_browser_max(self):
        """Browser ceiling (600s) is higher than the generic MAX_TOOL_TIMEOUT (120s)."""
        assert compute_step_timeout("browser_task_tool", 9999.0) == MAX_BROWSER_TOOL_TIMEOUT_SECONDS


@pytest.mark.unit
class TestComputeStepTimeoutImage:
    """Image tools get a dedicated floor AND a dedicated ceiling.

    Measured against gpt-image-2 in production on 2026-07-27:

    ==========================  =========
    Parameters                  Latency
    ==========================  =========
    ``medium`` ``1024x1536``      47.2 s
    ``high`` ``1024x1536``       138.3 s
    ==========================  =========

    The old policy was a 90 s floor under the *generic* 120 s ceiling, so
    ``quality=high`` could not succeed at any setting — 138.3 s exceeds the
    ceiling itself, which is why raising ``IMAGE_GENERATION_TOOL_TIMEOUT_SECONDS``
    in ``.env`` would not have helped. Production 2026-07-27 05:18: the step was
    killed at exactly 90 s, no image, and nothing re-runs a failed step, so the
    failure was final.
    """

    @pytest.mark.parametrize("tool_name", ["generate_image", "edit_image"])
    def test_default_floor_covers_the_measured_high_quality_latency(self, tool_name: str):
        """The floor must sit above 138.3 s, or `high` fails by construction."""
        assert compute_step_timeout(tool_name, None) > 138.3

    @pytest.mark.parametrize("tool_name", ["generate_image", "edit_image"])
    def test_planner_request_below_floor_is_raised(self, tool_name: str):
        """A planner asking for 30 s must not undercut the family floor."""
        floor = compute_step_timeout(tool_name, None)
        assert compute_step_timeout(tool_name, 30.0) == floor

    @pytest.mark.parametrize("tool_name", ["generate_image", "edit_image"])
    def test_ceiling_is_dedicated_not_the_generic_one(self, tool_name: str):
        """Image tools no longer cap at the generic 120 s — below the measurement."""
        ceiling = compute_step_timeout(tool_name, 9999.0)
        assert ceiling > MAX_TOOL_TIMEOUT_SECONDS
        assert ceiling >= get_settings().max_image_generation_tool_timeout_seconds

    @pytest.mark.parametrize("tool_name", ["generate_image", "edit_image"])
    def test_floor_stays_under_the_ceiling(self, tool_name: str):
        """A floor above its own ceiling would silently clamp back down."""
        assert compute_step_timeout(tool_name, None) <= compute_step_timeout(tool_name, 9999.0)


@pytest.mark.unit
@pytest.mark.parametrize("tool_name", ["claude_server_inspect_tool", "claude_server_act_tool"])
class TestComputeStepTimeoutDevops:
    """Both operations tools wait on a host: a 120s floor + generic ceiling."""

    def test_defaults_to_devops_floor(self, tool_name: str):
        assert compute_step_timeout(tool_name, None) == 120.0

    def test_floor_is_enforced(self, tool_name: str):
        """Planner asked 10s → bumped to 120s devops floor."""
        assert compute_step_timeout(tool_name, 10.0) == 120.0


@pytest.mark.unit
@pytest.mark.usefixtures("short_slots")
class TestComputeStepTimeoutMcpReactTask:
    """MCP iterative task tools (`{server}_task`) use their own Settings pair (audit D1)."""

    def test_defaults_to_mcp_react_floor(self):
        floor = float(get_settings().mcp_react_step_timeout_seconds)
        assert compute_step_timeout("excalidraw_task", None) == floor

    def test_planner_request_below_floor_is_raised(self):
        """Planner asked 60s but the MCP react floor (300s default) wins."""
        floor = float(get_settings().mcp_react_step_timeout_seconds)
        assert compute_step_timeout("excalidraw_task", 60.0) == floor

    def test_planner_request_above_ceiling_is_capped_to_mcp_react_max(self):
        """MCP react ceiling (600s default) is higher than the generic 120s."""
        ceiling = float(get_settings().mcp_react_step_max_timeout_seconds)
        assert compute_step_timeout("excalidraw_task", 9999.0) == ceiling

    def test_generic_max_does_not_clamp_mcp_react_task(self):
        """The 120s generic ceiling must NOT apply — this is the exact D1 bug.

        Pick a planner request strictly between the MCP-react floor and ceiling
        (read from settings, never hard-coded) so it is neither raised to the
        floor nor capped to the ceiling: it must pass through unchanged and, in
        particular, exceed the generic ``MAX_TOOL_TIMEOUT_SECONDS`` (120 s).
        """
        cfg = get_settings()
        floor = float(cfg.mcp_react_step_timeout_seconds)
        ceiling = float(cfg.mcp_react_step_max_timeout_seconds)
        request = (floor + ceiling) / 2  # strictly inside (floor, ceiling)
        result = compute_step_timeout("notion_task", request)
        assert result == request
        assert result > MAX_TOOL_TIMEOUT_SECONDS

    def test_browser_task_tool_is_not_treated_as_mcp_react(self):
        """`browser_task_tool` ends in `_tool`, not the bare `_task` suffix → browser family."""
        assert compute_step_timeout("browser_task_tool", None) == BROWSER_TOOL_TIMEOUT_SECONDS

    def test_subagent_tool_is_not_treated_as_mcp_react(self):
        """`delegate_to_sub_agent_tool` ends in `_tool` → sub-agent family, not MCP react."""
        sub_floor = float(get_settings().subagent_tool_timeout_seconds)
        assert compute_step_timeout("delegate_to_sub_agent_tool", None) == sub_floor


@pytest.mark.unit
class TestComputeStepTimeoutWebResearch:
    """Web-research tools (Perplexity-backed) get their own Settings pair.

    Production 2026-08-14→20: ``unified_web_search_tool`` steps were killed at
    exactly 30 s (the generic floor the planner requested) while the Perplexity
    synthesis legitimately takes longer — 6 ``step_execution_timeout`` in 7
    days, each one a final failure for the user's research.
    """

    @pytest.mark.parametrize(
        "tool_name",
        ["unified_web_search_tool", "perplexity_search_tool", "perplexity_ask_tool"],
    )
    def test_defaults_to_web_research_floor(self, tool_name: str):
        floor = float(get_settings().web_research_tool_timeout_seconds)
        assert compute_step_timeout(tool_name, None) == floor
        assert floor > DEFAULT_TOOL_TIMEOUT_SECONDS

    def test_planner_request_below_floor_is_raised(self):
        """The measured failure: planner asked 30 s → family floor wins."""
        floor = float(get_settings().web_research_tool_timeout_seconds)
        assert compute_step_timeout("unified_web_search_tool", 30.0) == floor

    def test_planner_request_above_ceiling_is_capped(self):
        ceiling = float(get_settings().max_web_research_tool_timeout_seconds)
        assert compute_step_timeout("unified_web_search_tool", 9999.0) == ceiling

    def test_floor_stays_under_the_ceiling(self):
        assert compute_step_timeout("unified_web_search_tool", None) <= compute_step_timeout(
            "unified_web_search_tool", 9999.0
        )

    def test_brave_stays_generic(self):
        """Direct Brave calls are fast (5 s HTTP timeout) — not in this family."""
        assert compute_step_timeout("brave_search_tool", None) == DEFAULT_TOOL_TIMEOUT_SECONDS


@pytest.mark.unit
class TestComputeStepTimeoutGeneric:
    """Regular tools: DEFAULT floor, MAX_TOOL_TIMEOUT ceiling. No floor enforcement."""

    @pytest.mark.parametrize(
        "tool_name",
        [
            "brave_search_tool",
            "fetch_web_page_tool",
            "get_events_tool",
        ],
    )
    def test_defaults_to_generic_default(self, tool_name: str):
        assert compute_step_timeout(tool_name, None) == DEFAULT_TOOL_TIMEOUT_SECONDS

    def test_planner_can_request_below_default(self):
        """Regular tools: planner can ask for less than the default (no floor enforcement)."""
        # A regular tool with a 10s planner-requested timeout stays at 10s.
        assert compute_step_timeout("brave_search_tool", 10.0) == 10.0

    def test_planner_request_capped_at_generic_max(self):
        """Regular tools cap at 120s — sub-agent ceiling (300s) does NOT apply."""
        assert compute_step_timeout("brave_search_tool", 9999.0) == MAX_TOOL_TIMEOUT_SECONDS

    def test_unknown_tool_name_uses_generic_policy(self):
        """An unknown tool name falls back to generic floor / ceiling."""
        assert compute_step_timeout("some_future_tool", None) == DEFAULT_TOOL_TIMEOUT_SECONDS

    def test_none_tool_name_uses_generic_policy(self):
        """`step.tool_name = None` (CONDITIONAL step) falls back to generic policy."""
        assert compute_step_timeout(None, None) == DEFAULT_TOOL_TIMEOUT_SECONDS


@pytest.mark.unit
class TestComputeStepTimeoutIsolation:
    """Per-family policies do not bleed across each other."""

    def test_subagent_ceiling_does_not_apply_to_regular_tools(self):
        """A 250s planner request on a regular tool clamps to 120s, NOT 300s (sub-agent ceiling)."""
        result = compute_step_timeout("brave_search_tool", 250.0)
        assert result == MAX_TOOL_TIMEOUT_SECONDS

    def test_browser_ceiling_does_not_apply_to_regular_tools(self):
        """A 500s planner request on a regular tool clamps to 120s, NOT 600s (browser ceiling)."""
        result = compute_step_timeout("brave_search_tool", 500.0)
        assert result == MAX_TOOL_TIMEOUT_SECONDS

    def test_subagent_floor_does_not_apply_to_regular_tools(self):
        """A 5s planner request on a regular tool stays at 5s, NOT bumped to 180s."""
        result = compute_step_timeout("brave_search_tool", 5.0)
        assert result == 5.0


@pytest.mark.unit
class TestComputeStepTimeoutSkillRuns:
    """A skill's script or command is bounded by the sandbox, never cut before it (ADR-327)."""

    def test_a_command_step_waits_exactly_the_sandbox_s_whole_budget(self):
        wall = get_settings().skill_command_wall_seconds
        assert compute_step_timeout("run_skill_command", None) == wall
        assert compute_step_timeout("run_skill_command", 5.0) == wall
        assert compute_step_timeout("run_skill_command", 10_000.0) == wall

    def test_a_script_step_waits_the_script_s_budget_and_its_startup(self):
        wall = get_settings().skills_script_wall_seconds
        assert compute_step_timeout("run_skill_script", None) == wall
        assert compute_step_timeout("run_skill_script", 1.0) == wall


@pytest.fixture
def slots() -> Iterator[dict[str, dict[str, Any]]]:
    """Rows of ``llm_config_overrides``, as the in-memory cache serves them."""
    rows: dict[str, dict[str, Any]] = {}
    with patch(
        "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
        side_effect=rows.get,
    ):
        yield rows


@pytest.fixture
def short_slots(slots: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every slot answers within a second: the family's own bound is the one under test.

    A slot's timeout lifts a family's floor (``TestTheSlotOutranksTheFamily``); the family
    tests isolate themselves from whatever the shipped defaults hold.
    """
    for slot in LLM_DEFAULTS:
        slots[slot] = {"timeout_seconds": 1}
    return slots


@pytest.mark.unit
class TestTheSlotOutranksTheFamily:
    """The environment never cuts a call before the timeout its slot holds in base."""

    @pytest.mark.parametrize("tool", sorted(TOOL_LLM_SLOTS))
    def test_a_step_waits_for_every_call_its_tool_makes(
        self, tool: str, slots: dict[str, Any]
    ) -> None:
        """ReAct asks for no timeout, so the step's default is all a call gets."""
        far_past_every_ceiling = 3000
        for slot in TOOL_LLM_SLOTS[tool]:
            slots[slot] = {"timeout_seconds": far_past_every_ceiling}

        expected = far_past_every_ceiling * len(TOOL_LLM_SLOTS[tool])
        assert compute_step_timeout(tool, None) > expected

    @pytest.mark.parametrize("tool", sorted(TOOL_LLM_SLOTS))
    def test_the_planner_cannot_ask_for_less_than_the_slot(
        self, tool: str, slots: dict[str, Any]
    ) -> None:
        for slot in TOOL_LLM_SLOTS[tool]:
            slots[slot] = {"timeout_seconds": 3000}

        assert compute_step_timeout(tool, 1.0) == compute_step_timeout(tool, None)

    @pytest.mark.parametrize("tool", sorted(TOOL_LLM_SLOTS))
    def test_a_short_slot_leaves_the_family_s_bound_standing(
        self, tool: str, slots: dict[str, Any]
    ) -> None:
        """The slot lifts a bound, it never shortens one the environment grants."""
        with_defaults = compute_step_timeout(tool, None)
        for slot in TOOL_LLM_SLOTS[tool]:
            slots[slot] = {"timeout_seconds": 1}

        assert compute_step_timeout(tool, None) <= with_defaults
        assert compute_step_timeout(tool, None) >= get_settings().default_tool_timeout_seconds

    def test_the_planner_may_still_ask_for_more_up_to_the_ceiling(
        self, slots: dict[str, Any]
    ) -> None:
        settings = get_settings()
        slots["document_generation"] = {"timeout_seconds": 1}
        ceiling = settings.max_document_generation_tool_timeout_seconds

        assert compute_step_timeout("generate_document", ceiling * 2) == ceiling

    def test_a_page_and_a_document_wait_for_their_own_slots(self, slots: dict[str, Any]) -> None:
        slots["interactive_page"] = {"timeout_seconds": 3000}

        step = compute_step_timeout("generate_interactive_page", None)

        # A page is written, run, and written again once when its run finds it at fault
        # (ADR-370 amendment 2026-12-24): two calls of its slot, and its two runs beside
        # them, each for as long as it may last (its place in the browser included).
        runs = 2 * get_settings().interactive_page_run_wall_seconds
        assert step == 2 * 3000 + LLM_RUN_BOUND_MARGIN_SECONDS + runs
        assert compute_step_timeout("generate_document", None) < step

    def test_the_runs_of_a_page_are_waited_for_whatever_their_budget(
        self, slots: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        slots["interactive_page"] = {"timeout_seconds": 3000}
        monkeypatch.setattr(get_settings(), "interactive_page_run_check_seconds", 100.0)

        step = compute_step_timeout("generate_interactive_page", None)

        runs = 2 * (100.0 + BROWSER_OFFLINE_RUN_GRACE_SECONDS)
        assert step == 2 * 3000 + LLM_RUN_BOUND_MARGIN_SECONDS + runs

    @pytest.mark.parametrize("slot", ["mcp_react_agent", "mcp_app_react_agent"])
    def test_a_server_task_waits_for_the_slot_it_may_run_on(
        self, slot: str, slots: dict[str, Any]
    ) -> None:
        """One server runs on one of the two slots: neither is added to the other."""
        slots[slot] = {"timeout_seconds": 3000}

        step = compute_step_timeout("weather_server_task", None)

        assert step == 3000 + LLM_RUN_BOUND_MARGIN_SECONDS

    def test_a_tool_that_calls_no_model_keeps_its_family(self, slots: dict[str, Any]) -> None:
        settings = get_settings()
        slots["document_generation"] = {"timeout_seconds": 3000}

        assert (
            compute_step_timeout("list_contacts_tool", None)
            == settings.default_tool_timeout_seconds
        )

    def test_every_declared_slot_exists(self) -> None:
        declared = {slot for slots_of in TOOL_LLM_SLOTS.values() for slot in slots_of}

        assert declared <= set(LLM_DEFAULTS)
