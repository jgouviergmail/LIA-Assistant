"""
Tests for Agent Registry.

What the registry still is: the catalogue of an agent turn and the two
dependencies the graph is compiled with. The half that built and cached compiled
per-domain agents left with the generic agent builder (ADR-107 amendment
2026-12-22 (b)): its tests left with it, and one test below holds it gone.
"""

from unittest.mock import Mock

from src.domains.agents import registry as registry_package
from src.domains.agents.registry import (
    AgentRegistry,
    get_global_registry,
    reset_global_registry,
    set_global_registry,
)


class TestAgentRegistryBasics:
    """The dependencies the registry holds for whoever compiles the graph."""

    def test_registry_initialization(self):
        """A registry built with nothing holds nothing."""
        registry = AgentRegistry()
        assert registry.get_checkpointer() is None
        assert registry.get_store() is None

    def test_registry_with_dependencies(self):
        """The checkpointer and the store it was given are the ones it hands back."""
        mock_checkpointer = Mock()
        mock_store = Mock()

        registry = AgentRegistry(checkpointer=mock_checkpointer, store=mock_store)

        assert registry.get_checkpointer() is mock_checkpointer
        assert registry.get_store() is mock_store

    def test_no_compiled_agent_can_be_registered_or_asked_for(self):
        """A domain is its manifests (ADR-371): the registry builds no agent.

        The registration, the lazy build and their three errors had one caller, a
        boot line registering an agent nothing ever asked for. Whoever brings a
        compiled agent back meets this test first, and ADR-107's amendment (b).
        """
        for gone in ("register_agent", "get_agent", "list_agents"):
            assert not hasattr(AgentRegistry, gone), gone
        for gone in ("AgentRegistryError", "AgentNotFoundError", "AgentAlreadyRegisteredError"):
            assert not hasattr(registry_package, gone), gone


class TestRegistryStats:
    """What the registry says of itself."""

    def test_get_stats_empty(self):
        """An empty registry reports no dependency and an empty catalogue."""
        stats = AgentRegistry().get_stats()

        assert stats == {
            "has_checkpointer": False,
            "has_store": False,
            "catalogue": {"agent_manifests": 0, "tool_manifests": 0, "agents": [], "tools": []},
        }

    def test_get_stats_names_the_dependencies_it_holds(self):
        """The two dependencies are reported as held, never returned in the stats."""
        stats = AgentRegistry(checkpointer=Mock(), store=Mock()).get_stats()

        assert stats["has_checkpointer"] is True
        assert stats["has_store"] is True


class TestGlobalRegistry:
    """The registry is one per application."""

    def teardown_method(self):
        """Reset global registry after each test."""
        reset_global_registry()

    def test_get_global_registry(self):
        """Two reads return the same instance."""
        assert get_global_registry() is get_global_registry()

    def test_set_global_registry(self):
        """The registry set at boot is the one every reader gets."""
        custom_registry = AgentRegistry(store=Mock())

        set_global_registry(custom_registry)

        assert get_global_registry() is custom_registry

    def test_reset_global_registry(self):
        """A reset drops the instance: the next read builds another."""
        before = get_global_registry()

        reset_global_registry()

        assert get_global_registry() is not before
