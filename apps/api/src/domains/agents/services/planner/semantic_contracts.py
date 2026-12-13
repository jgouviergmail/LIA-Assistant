"""Compact published field presence constraints for planning.

A field's meaning is not published here: what a field may feed is said by the
dependency section and the linking hints, which read the ontology through
``semantic/source_grounding.py`` (ADR-335 amendment 2026-12-06).
"""

from collections.abc import Sequence

from src.domains.agents.registry.catalogue import OutputFieldSchema


def output_contracts(outputs: Sequence[OutputFieldSchema]) -> list[dict[str, object]]:
    """The nullable outputs, the one presence fact the planner cannot read from the paths."""
    return [{"path": output.path, "nullable": True} for output in outputs if output.nullable]
