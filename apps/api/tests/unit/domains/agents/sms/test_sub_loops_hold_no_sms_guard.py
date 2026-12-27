"""No sub-loop can hold SMS evidence: the fact that made the SMS model boundary unnecessary.

A copy of an SMS reaches a model through the graph's own nodes, and each of them revalidates
it against the person's live authority first (``sms/state_policy.guard_sms_state``). A sub-loop
(``tools/react_runner.ReactSubAgentRunner``: the research sub-agent, the browser, an MCP server,
a skill) makes its own model calls with no such revalidation. That is sound only while nothing
a sub-loop binds can put SMS evidence in its messages.

An agent-loop boundary once stood there (``SmsModelBoundary``). No loop of the application
mounted it, and it left on 2026-12-22 (ADR-107 amendment (c)). This guard holds what replaced
it: every sub-loop is declared with the reason it cannot hold SMS, and the one whose toolset an
operator can widen is refused every tool that carries SMS, whatever its whitelist says.

That refusal is written nowhere else. It follows from the SMS read tools declaring no
``mutation_policy`` while a research sub-agent admits declared readers only, and the last test
shows it: declare them ``read`` and they are bound. Whoever sees this guard fail decides to
keep SMS out of that loop or to revalidate inside it; neither is this test's to choose.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from langchain_core.tools import BaseTool
from langgraph.store.memory import InMemoryStore

from src.core.constants import MCP_TOOL_NAME_PREFIX
from src.core.tool_context_scope import ChildToolContextScope, tool_context_scope
from src.domains.agents.context import (
    ContextTypeDefinition,
    ContextTypeRegistry,
    ToolContextManager,
)
from src.domains.agents.effects.runtime import reset_policy_cache, resolve_policy
from src.domains.agents.registry import agent_registry as registry_module
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.sms.catalogue_manifests import SMS_AGENT_MANIFEST, SMS_TOOL_MANIFESTS
from src.domains.agents.sms.message_policy import _CONTEXT_TOOLS
from src.domains.agents.sms.schemas import SMS_TOOL_MODELS
from src.domains.agents.tools.browser_page_tools import BROWSER_PAGE_TOOLS
from src.domains.agents.tools.person_tools import get_person_overview_tool
from src.domains.agents.tools.sms_tools import get_sms_tool, list_sms_tool, search_sms_tool
from src.domains.agents.tools.tool_registry import ensure_tools_loaded, get_all_tools
from src.domains.resident.charter import GESTURES
from src.domains.skills.tools import skills_isolated_tools, skills_runner_tools
from src.domains.sub_agents.constants import SUBAGENT_DEFAULT_BLOCKED_TOOLS
from src.domains.sub_agents.skill_resolver import resolve_tools_for_subagent

pytestmark = [pytest.mark.unit]

_SRC = Path(__file__).resolve().parents[5] / "src"
_RUNNER = "ReactSubAgentRunner"

#: Every module that starts a sub-loop, with the reason that loop cannot hold SMS evidence.
#: A fifth one is declared here, with its reason, or this guard stays red.
SUB_LOOPS: dict[str, str] = {
    "domains/agents/tools/sub_agent_tools.py": (
        "binds what resolve_tools_for_subagent admits: declared readers only, and no tool "
        "carrying SMS declares itself one (proved below, whatever the whitelist)"
    ),
    "domains/agents/tools/browser_tools.py": "binds BROWSER_PAGE_TOOLS, the page tools alone",
    "domains/agents/tools/mcp_react_tools.py": (
        "binds the tools of one MCP server, whose names carry the adapter's prefix and are "
        "never a native tool's"
    ),
    "domains/agents/nodes/response_skill_runner.py": (
        "binds the skill runner's own tools (scripts, commands, resources)"
    ),
    "domains/agents/api/resident_mind.py": (
        "binds the gestures of a lived-in account's holder, no tool of the registry: a gesture "
        "hands back LIA's answer as the chat shows it, never a tool's result"
    ),
    "domains/agents/services/proactive_work.py": (
        "binds the account's reading tools minus every SMS carrier (SMS_EVIDENCE_TOOLS), and its "
        "task never quotes the SMS section; a subject resting on an SMS is written in one call, "
        "revalidated before and after (heartbeat/work)"
    ),
}

#: The tools whose result is SMS evidence: a sub-loop never binds one.
PERSON_OVERVIEW = "get_person_overview_tool"
SMS_CARRIERS = frozenset(SMS_TOOL_MODELS) | {PERSON_OVERVIEW}

#: The tools that read back what a loop's OWN tools saved: in a sub-loop that is the
#: sub-loop's space, which no SMS carrier can have filled.
OWN_SPACE_READERS = frozenset({"get_context_list", "get_context_state", "resolve_reference"})

_SMS_READ_TOOLS = (get_sms_tool, list_sms_tool, search_sms_tool)
_ISOLATION_DOMAIN = "sub_loop_isolation_probe"


def starts_a_sub_loop(source: str) -> bool:
    """Whether a module's code builds a ``ReactSubAgentRunner``, however it names it.

    Args:
        source: The module's source text.

    Returns:
        True when a call constructs the runner (``Runner(...)`` or ``module.Runner(...)``).
    """
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == _RUNNER:
            return True
        if isinstance(func, ast.Attribute) and func.attr == _RUNNER:
            return True
    return False


def _tool(candidate: object) -> BaseTool:
    """A registered LangChain tool, or the test is not reading what it thinks it reads."""
    assert isinstance(candidate, BaseTool), f"{candidate!r} is not a LangChain tool"
    return candidate


def _names(tools: object) -> set[str]:
    assert isinstance(tools, list | tuple)
    return {_tool(tool).name for tool in tools}


@pytest.fixture
def catalogue() -> Iterator[AgentRegistry]:
    """The real catalogue as the global registry, with the SMS manifests whatever the flag says.

    ``resolve_policy`` reads the global registry and memoises: both are restored, so this file
    never becomes another file's flake.
    """
    previous = registry_module._global_registry
    ensure_tools_loaded()
    registry = AgentRegistry()
    initialize_catalogue(registry)
    registry.register_agent_manifest(SMS_AGENT_MANIFEST, override=True)
    for manifest in SMS_TOOL_MANIFESTS:
        registry.register_tool_manifest(manifest, override=True)
    registry_module._global_registry = registry
    reset_policy_cache()
    try:
        yield registry
    finally:
        registry_module._global_registry = previous
        reset_policy_cache()


def _bound(allowed: list[str]) -> set[str]:
    """What a research sub-agent is bound to, over every tool the process knows.

    The policy is read by the production reader, from the global registry.
    """
    every = {_tool(tool).name: _tool(tool) for tool in get_all_tools().values()}
    for carrier in (*_SMS_READ_TOOLS, get_person_overview_tool):
        every.setdefault(_tool(carrier).name, _tool(carrier))
    return _names(
        resolve_tools_for_subagent(
            allowed_tools=allowed,
            blocked_tools=SUBAGENT_DEFAULT_BLOCKED_TOOLS,
            all_tools=list(every.values()),
            policy_of=resolve_policy,
        )
    )


def carriers_a_sub_agent_can_bind(whitelist: list[str]) -> set[str]:
    """The SMS carriers a research sub-agent would be bound to under this whitelist."""
    return _bound(whitelist) & SMS_CARRIERS


def test_every_sub_loop_is_declared_with_its_reason() -> None:
    found = {
        path.relative_to(_SRC).as_posix()
        for path in _SRC.rglob("*.py")
        if starts_a_sub_loop(path.read_text(encoding="utf-8"))
    }

    assert found == set(SUB_LOOPS), (
        "A sub-loop makes its own model calls with no SMS revalidation. Declare the new one in "
        "SUB_LOOPS with the reason it cannot hold SMS evidence, or remove the stale entry: "
        f"undeclared {sorted(found - set(SUB_LOOPS))}, gone {sorted(set(SUB_LOOPS) - found)}"
    )
    assert all(reason.strip() for reason in SUB_LOOPS.values())


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('runner = ReactSubAgentRunner("subagent", "subagent_react_prompt")', True),
        ('run = ReactSubAgentRunner(llm_type="x", prompt_name="y").run(task="t")', True),
        ('runner = react_runner.ReactSubAgentRunner("x", "y")', True),
        ("from src.domains.agents.tools.react_runner import ReactSubAgentRunner", False),
        ('note = "ReactSubAgentRunner(...) is the one loop"', False),
        ("class ReactSubAgentRunner:\n    pass", False),
    ],
)
def test_the_census_sees_a_runner_however_it_is_built(source: str, expected: bool) -> None:
    assert starts_a_sub_loop(source) is expected


def test_every_tool_the_sms_policy_knows_is_placed() -> None:
    """A name added to the policy's own lists is a carrier or an own-space reader: decided."""
    assert set(SMS_TOOL_MODELS) | set(_CONTEXT_TOOLS) == SMS_CARRIERS | OWN_SPACE_READERS
    assert not SMS_CARRIERS & OWN_SPACE_READERS


@pytest.mark.parametrize(
    "whitelist",
    [
        pytest.param([], id="an empty whitelist: every declared reader"),
        pytest.param(sorted(SMS_CARRIERS), id="the carriers named by the operator"),
        pytest.param(
            sorted(SMS_CARRIERS | OWN_SPACE_READERS), id="carriers and context readers named"
        ),
    ],
)
def test_a_research_sub_agent_is_refused_every_sms_carrier(
    catalogue: AgentRegistry, whitelist: list[str]
) -> None:
    for carrier in sorted(SMS_CARRIERS):
        assert resolve_policy(carrier) != "read", (
            f"{carrier} now declares itself a reader: a research sub-agent can be bound to it, "
            "in a loop that revalidates no SMS"
        )

    assert carriers_a_sub_agent_can_bind(whitelist) == set()
    if not whitelist:
        # Not vacuous: with no whitelist the resolver does bind the declared readers.
        assert len(_bound(whitelist)) > len(SMS_CARRIERS)


def test_the_refusal_rests_on_the_undeclared_policy(catalogue: AgentRegistry) -> None:
    """The failing case, on the real chain: an SMS read tool declaring ``read`` is bound."""
    for manifest in SMS_TOOL_MANIFESTS:
        catalogue.register_tool_manifest(replace(manifest, mutation_policy="read"), override=True)
    reset_policy_cache()

    assert {resolve_policy(name) for name in SMS_TOOL_MODELS} == {"read"}
    assert carriers_a_sub_agent_can_bind([]) == set(SMS_TOOL_MODELS)
    assert carriers_a_sub_agent_can_bind(sorted(SMS_CARRIERS)) == set(SMS_TOOL_MODELS)


def test_the_fixed_toolsets_hold_no_sms_carrier() -> None:
    carriers_and_readers = SMS_CARRIERS | OWN_SPACE_READERS

    assert not _names(list(BROWSER_PAGE_TOOLS)) & carriers_and_readers
    assert not _names(skills_runner_tools) & carriers_and_readers
    assert not _names(skills_isolated_tools) & carriers_and_readers
    assert GESTURES and not set(GESTURES) & carriers_and_readers


def test_an_mcp_tool_never_takes_a_carrier_s_name() -> None:
    assert not [name for name in SMS_CARRIERS if name.startswith(f"{MCP_TOOL_NAME_PREFIX}_")]


async def test_a_sub_loop_reads_back_its_own_space_never_its_parent_s() -> None:
    """What the context readers return in a sub-loop is what that sub-loop saved."""
    if _ISOLATION_DOMAIN not in ContextTypeRegistry._registry:
        ContextTypeRegistry.register(
            ContextTypeDefinition(
                domain=_ISOLATION_DOMAIN,
                agent_name="test_agent",
                context_type=_ISOLATION_DOMAIN,
                primary_id_field="id",
                display_name_field="name",
                reference_fields=["name"],
            )
        )
    owner, runtime_id = str(uuid4()), uuid4()
    root = tool_context_scope(str(runtime_id), runtime_id)
    child = tool_context_scope(f"subagent_{owner}", runtime_id)
    store, manager = InMemoryStore(), ToolContextManager()

    await manager.save_list(
        user_id=owner,
        session_id=root,
        domain=_ISOLATION_DOMAIN,
        items=[{"id": "1", "name": "saved by the parent turn"}],
        metadata={"turn_id": 1, "total_count": 1, "timestamp": "2026-12-22T20:00:00Z"},
        store=store,
    )

    assert isinstance(child, ChildToolContextScope) and root == str(runtime_id)
    assert await manager.get_list(owner, root, _ISOLATION_DOMAIN, store) is not None
    assert await manager.get_list(owner, child, _ISOLATION_DOMAIN, store) is None
