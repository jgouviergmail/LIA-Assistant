"""Every registered agent's domain must be a domain the system knows.

There was already a guard for this, and it could not see the problem. It walks
the registry OUTWARD — for each declared domain, its declared agent names —
so an agent whose domain was never declared is invisible to it by construction.
That is a false negative in the guard's shape, not an oversight in its use, and
it is why two agents shipped for months emitting a warning at every catalogue
rebuild.

This one walks the other way: from the manifests INWARD. An agent whose domain
is neither in ``DOMAIN_REGISTRY``, nor a dynamic MCP domain, nor a declared
platform capability fails the build.

Deliberately a CI guard and not a boot-time assert, though the repository's own
doctrine suggests one for registries: here an assert would crash production the
day someone adds an agent named off-convention. The build failing is the same
protection without the outage.

And one function says where an agent lives (``home_domain``): the catalogue once read the
domain in the agent's name while this guard asked the taxonomy, and the four self-diagnosis
tools were offered to no plan for four months behind a green build (ADR-404).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.domains.agents.registry import agent_manifest_definitions as defs
from src.domains.agents.registry.domain_exemptions import is_platform_domain
from src.domains.agents.registry.domain_taxonomy import (
    DOMAIN_REGISTRY,
    home_domain,
    is_mcp_domain,
)

pytestmark = pytest.mark.unit

_API = next(p for p in Path(__file__).resolve().parents if (p / "src" / "main.py").is_file())

#: The modules that take the suffix off an agent's name, and what each reads there.
_NAME_READERS = {
    "src/domains/agents/registry/domain_taxonomy.py": "the door itself",
    "src/domains/agents/registry/mcp_domains.py": "MCP servers alone, the door is built on it",
    "src/domains/agents/registry/catalogue.py": "MCP servers alone",
    "src/domains/agents/effects/treatment_labels.py": "a label, one for all MCP servers",
    "src/domains/agents/expressivity/activity.py": "what an agent does, not where it lives",
    "src/infrastructure/observability/decorators.py": "the label of a metric",
}


def _declared_manifests() -> list[object]:
    """Every AgentManifest defined in the definitions module."""
    from src.domains.agents.registry.catalogue import AgentManifest

    return [
        value
        for name, value in vars(defs).items()
        if isinstance(value, AgentManifest) and not name.startswith("_")
    ]


class TestEveryAgentHasAKnownDomain:
    def test_there_are_manifests_to_check(self) -> None:
        """Guards the guard: an import rename would make the rest vacuous."""
        assert len(_declared_manifests()) >= 10

    def test_every_agent_resolves_to_a_domain_the_system_knows(self) -> None:
        unknown: list[str] = []
        for manifest in _declared_manifests():
            name = manifest.name  # type: ignore[attr-defined]
            domain = home_domain(name)
            if domain in DOMAIN_REGISTRY or is_mcp_domain(domain) or is_platform_domain(domain):
                continue
            unknown.append(f"{name} -> {domain}")

        assert not unknown, (
            "These agents resolve to a domain nothing declares, so a "
            "domain-filtered catalogue would silently omit them: "
            f"{unknown}. Register the domain, rename the agent onto an "
            "existing one, or declare it a platform capability."
        )

    def test_the_diagnostics_agent_sits_under_devops(self) -> None:
        """Its own manifest points at devops_agent as the acting counterpart,
        and the devops domain description already covers deployment
        diagnostics and production error analysis word for word."""
        assert home_domain(defs.DIAGNOSTICS_AGENT_MANIFEST.name) == "devops"

    def test_the_python_sandbox_is_a_platform_capability_not_a_data_domain(self) -> None:
        """A DomainConfig REQUIRES a result_key, and this agent produces no
        domain payload — it returns a computation. Forcing it in would invent
        a `$steps.step_N.pythons` reference nothing can ever produce."""
        assert is_platform_domain(home_domain(defs.PYTHON_SANDBOX_AGENT_MANIFEST.name))


def _reads_an_agents_name(source: str) -> bool:
    """Whether a module takes an agent's name apart: the suffix alone, or a cut at underscores.

    ``f"{domain}_agent"`` builds a name and reads none.
    """
    tree = ast.parse(source)
    built = {
        id(part)
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for part in node.values
    }
    return any(
        (isinstance(node, ast.Constant) and node.value == "_agent" and id(node) not in built)
        or (isinstance(node, ast.Call) and _cuts_an_agents_name(node))
        for node in ast.walk(tree)
    )


def _cuts_an_agents_name(call: ast.Call) -> bool:
    """``manifest.agent.split("_")``, the registry's own reading until 2026-12-25."""
    return (
        isinstance(call.func, ast.Attribute)
        and call.func.attr in {"split", "rsplit", "partition", "rpartition"}
        and [arg.value for arg in call.args[:1] if isinstance(arg, ast.Constant)] == ["_"]
        and "agent" in ast.unparse(call.func.value)
    )


class TestOneFunctionSaysWhereAnAgentLives:
    @pytest.mark.parametrize(
        ("source", "reads"),
        [
            ('domain = manifest.agent.removesuffix("_agent")', True),
            ('domain = agent[: -len("_agent")]', True),
            ('domain = manifest.agent.split("_")[0]', True),
            ('agent = f"{domain}_agent"', False),
            ('agent = "contact_agent"', False),
            ('words = tool_name.split("_")', False),
            ('browser = user_agent.split("/")[0]', False),
        ],
    )
    def test_a_reading_is_told_from_a_building(self, source: str, reads: bool) -> None:
        assert _reads_an_agents_name(source) is reads

    def test_nobody_else_reads_a_domain_in_an_agents_name(self) -> None:
        readers = {
            path.relative_to(_API).as_posix()
            for path in (_API / "src").rglob("*.py")
            if ("_agent" in (source := path.read_text(encoding="utf-8")) or '("_"' in source)
            and _reads_an_agents_name(source)
        }

        assert readers == set(_NAME_READERS), (
            "The domain of a tool is asked of home_domain(manifest.agent). A module that reads an "
            "agent's name for something else is declared in _NAME_READERS with its reason, and one "
            "that stopped leaves it."
        )


class TestPlatformExemptionIsNarrow:
    def test_it_never_swallows_a_real_data_domain(self) -> None:
        for domain in ("email", "contact", "event", "task", "devops"):
            assert not is_platform_domain(domain), (
                f"'{domain}' is a data domain; exempting it would hide exactly "
                "the mistake this guard exists to catch."
            )

    def test_an_unknown_name_is_not_exempt_by_accident(self) -> None:
        assert not is_platform_domain("whatever")
        assert not is_platform_domain("")
