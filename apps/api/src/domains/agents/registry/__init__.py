"""
Agent Registry Package.

The catalogue of an agent turn (manifests, tool instances, domain index) and the
two dependencies the graph is compiled with.
"""

from .agent_registry import (
    AgentRegistry,
    get_global_registry,
    reset_global_registry,
    set_global_registry,
)

__all__ = [
    "AgentRegistry",
    "get_global_registry",
    "reset_global_registry",
    "set_global_registry",
]
