"""The closed list a parameter's producer chooses from, read in ONE place (ADR-184 amendment).

A closed list the validator enforces is published to whoever produces the value
(ADR-184), WITH what each value means: on 2026-12-13 the planner read the cinema
tool's ``view`` as bare codes, wrote the tool's prose instead, and the tool refused
it. The planner, the initiative and the guard holding every description to its
values read a parameter's closed list here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from src.core.constants import CLOSED_LIST_NAMEABLE_MAX

if TYPE_CHECKING:
    from src.domains.agents.registry.catalogue import ParameterSchema

#: At or under this many values, a closed list's description names each one.
NAMEABLE_LIST_MAX: Final = CLOSED_LIST_NAMEABLE_MAX


def closed_values(parameter: ParameterSchema) -> tuple[str, ...]:
    """The values a parameter accepts when they form a closed list, else none.

    Args:
        parameter: A manifest parameter.

    Returns:
        Its ``enum`` constraint, else the ``enum`` of an array's items (a list of
        choices), as strings in declared order; empty when neither exists.
    """
    for constraint in getattr(parameter, "constraints", None) or ():
        if constraint.kind == "enum" and isinstance(constraint.value, list):
            return tuple(str(value) for value in constraint.value)
    schema = getattr(parameter, "schema", None)
    items = schema.get("items") if isinstance(schema, dict) else None
    if isinstance(items, dict) and isinstance(items.get("enum"), list):
        return tuple(str(value) for value in items["enum"])
    return ()
