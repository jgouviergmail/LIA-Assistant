"""Fresh loading profiles exercise the real consumers of editorial metadata."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue import ToolManifest
    from src.domains.agents.semantic.expansion_service import SemanticExpansionService
    from src.domains.agents.semantic.type_registry import TypeRegistry

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("enabled", [False, True])
def test_editorial_readers_and_boot_guards_across_fresh_profiles(enabled: bool) -> None:
    code = (
        "import asyncio, json, runpy, sys\n"
        "from scripts.audit.semantic_bootstrap import canonicalize_settings\n"
        "with asyncio.Runner() as runner:\n"
        "    runner.get_loop()\n"
        "    canonicalize_settings()\n"
        "    result = runpy.run_path(sys.argv[1])['_loaded_profile'](sys.argv[2] == 'on', runner)\n"
        "    sys.stdout.write(json.dumps(result))\n"
    )
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-c",
            code,
            str(Path(__file__).resolve()),
            "on" if enabled else "off",
        ],
        cwd=Path(__file__).resolve().parents[7],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["registered"] > 0
    assert report["static"] >= report["registered"]
    assert report["selection_results"] == {
        "empty": False,
        "source": False,
        "consumer": False,
        "pair": True,
        "complete": True,
    }
    assert report["boot_refused"] == ["unheld_type", "malformed_role"]


def _load_registry(enabled: bool) -> AgentRegistry:
    """Compose a real offline registry before any optional tool-module import."""
    from src.core.config import settings
    from src.domains.feature_switches.registry import CAPABILITY_SPECS

    flags = {spec.env_flag for spec in CAPABILITY_SPECS.values()} | {"diagnostics_enabled"}
    for flag in flags:
        setattr(settings, flag, enabled)
    from src.domains.agents.tools.tool_registry import _FLAG_GATED_TOOL_MODULES

    for flag, _, _ in _FLAG_GATED_TOOL_MODULES:
        setattr(settings, flag, enabled)
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    registry = AgentRegistry()
    initialize_catalogue(registry)
    return registry


def _selection_results(loaded: list[ToolManifest], ontology: TypeRegistry) -> dict[str, bool]:
    from src.core.context import request_tool_manifests_ctx
    from src.domains.agents.nodes.initiative_node import _get_adjacent_read_only_manifests
    from src.domains.agents.nodes.initiative_semantic_bridges import build_semantic_candidate_lines
    from src.domains.agents.semantic.expansion_service import (
        generate_semantic_dependencies_for_prompt,
    )

    by_name = {manifest.name: manifest for manifest in loaded}
    source, consumer = by_name["get_places_tool"], by_name["get_current_weather_tool"]
    selections: dict[str, list[ToolManifest]] = {
        "empty": [],
        "source": [source],
        "consumer": [consumer],
        "pair": [source, consumer],
        "complete": loaded,
    }
    results: dict[str, bool] = {}
    for name, selected in selections.items():
        token = request_tool_manifests_ctx.set(selected)
        try:
            adjacent = _get_adjacent_read_only_manifests(["place"])
            assert {m.name for m in adjacent} <= {m.name for m in selected}
            dependencies = generate_semantic_dependencies_for_prompt(["place", "weather"])
            candidates = build_semantic_candidate_lines(ontology, ["place"], adjacent)
            expected = name in {"pair", "complete"}
            bridge = [line for line in dependencies.splitlines() if "physical_address:" in line]
            assert any("get_current_weather_tool" in line for line in bridge) == expected
            assert (
                any(
                    "physical_address" in line and "get_current_weather_tool" in line
                    for line in candidates
                )
                == expected
            ), (name, [m.name for m in adjacent], candidates)
            results[name] = expected
        finally:
            request_tool_manifests_ctx.reset(token)
    return results


def _check_evidence_expansion(service: SemanticExpansionService, runner: asyncio.Runner) -> None:
    assert runner.run(
        service.expand_domains_evidence_driven(["weather"], {"Contact"}, {"physical_address"}, 1)
    ) == ["weather", "contact"]
    assert runner.run(
        service.expand_domains_evidence_driven(["weather"], set(), {"physical_address"}, 1)
    ) == ["weather"]
    assert runner.run(
        service.expand_domains_evidence_driven(["weather"], {"Contact"}, {"physical_address"}, 0)
    ) == ["weather"]


def _editorial_gaps(ontology: TypeRegistry, static: list[ToolManifest]) -> dict[str, object]:
    from src.domains.agents.semantic.expansion_service import (
        collect_manifest_output_providers,
        collect_manifest_param_consumers,
    )

    providers = collect_manifest_output_providers(static)
    consumers = collect_manifest_param_consumers(static)
    return {
        item.name: {
            "source_domains": sorted(providers.get(item.name, set()) - set(item.source_domains)),
            "input_consumers": sorted(consumers.get(item.name, set()) - set(item.used_in_tools)),
        }
        for item in ontology.get_all()
    }


def _boot_rejections(registry: AgentRegistry) -> list[str]:
    from src.domains.agents.registry.value_contracts import SemanticFieldRole
    from src.infrastructure.startup.agents import _assert_catalogue_completeness
    from src.infrastructure.startup.errors import StartupCompletenessError

    consumer = registry.get_tool_manifest("get_current_weather_tool")
    assert consumer is not None
    refused: list[str] = []
    for name, role in (
        # A role accepting a type no card entity holds would refuse every chained source.
        ("unheld_type", SemanticFieldRole("location", ("devops_session_id",))),
        ("malformed_role", SemanticFieldRole("")),
    ):
        bad = replace(
            consumer,
            parameters=[
                replace(consumer.parameters[0], semantic_role=role),
                *consumer.parameters[1:],
            ],
        )
        registry.register_tool_manifest(bad, override=True)
        try:
            _assert_catalogue_completeness(registry)
        except StartupCompletenessError:
            refused.append(name)
        else:
            raise AssertionError(f"The startup guard accepted {name}")
        finally:
            registry.register_tool_manifest(consumer, override=True)
    return refused


def _loaded_profile(enabled: bool, runner: asyncio.Runner) -> dict[str, object]:
    registry = _load_registry(enabled)
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
    from src.domains.agents.registry.semantic_field_inventory import manifest_fields
    from src.domains.agents.registry.semantic_inventory import collect_static_manifests
    from src.domains.agents.semantic.expansion_service import get_expansion_service
    from src.domains.agents.semantic.registry_integrity import (
        registry_reference_errors,
        role_relation_errors,
    )
    from src.infrastructure.startup.agents import _assert_catalogue_completeness

    _assert_catalogue_completeness(registry)
    static = collect_static_manifests()
    loaded = registry.list_tool_manifests()
    service = get_expansion_service()
    ontology = service.registry
    assert not registry_reference_errors(ontology, DOMAIN_REGISTRY, {m.name for m in static})
    assert not role_relation_errors(ontology, manifest_fields(static))
    _check_evidence_expansion(service, runner)
    return {
        "profile": "on" if enabled else "off",
        "registered": len(loaded),
        "static": len(static),
        "selection_results": _selection_results(loaded, ontology),
        "boot_refused": _boot_rejections(registry),
        "editorial_gaps": _editorial_gaps(ontology, static),
    }
