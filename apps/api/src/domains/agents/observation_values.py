"""Bounded adapters for the typed objects a graph update can carry.

No walk through private attributes, properties, clients or stores. Every data contract
of THIS domain (a dataclass or a Pydantic model declared under ``src.domains.agents``:
the analysis, the routing decision, a plan, its validation verdicts with their issues, a
registry item, a tool's output) crosses by its declared fields only. A planning result
is summarised, so the catalogue it was built from is not copied whole into every update.
Any other object stays opaque, and the outer projector says so. The outer projector
owns redaction, fair cuts and bounds.
"""

from collections.abc import Iterable
from dataclasses import fields, is_dataclass
from itertools import islice

from pydantic import BaseModel

from src.core.constants import DEBUG_OBSERVATION_PROJECTION_NODES
from src.domains.agents.services.planner.planning_result import PlanningResult

#: The package whose data contracts may cross by their declared fields.
_AGENTS_PACKAGE = "src.domains.agents."


def _declared_fields(value: object) -> dict[str, object] | None:
    """A data contract of this domain by its declared fields; None for any other object.

    ``QueryIntelligence``, ``RouterOutput``, a plan or a tool's output are the turn's own
    facts. A class declared elsewhere (a client, a store, a provider SDK) is never walked.
    """
    if not type(value).__module__.startswith(_AGENTS_PACKAGE):
        return None
    names: Iterable[str]
    if isinstance(value, BaseModel):
        names = type(value).model_fields
    elif is_dataclass(value) and not isinstance(value, type):
        names = (item.name for item in fields(value))
    else:
        return None
    return {
        name: getattr(value, name) for name in islice(names, DEBUG_OBSERVATION_PROJECTION_NODES)
    }


def _planning(result: PlanningResult) -> dict[str, object]:
    """How a plan was obtained; the plan itself is the update's own ``execution_plan``."""
    catalogue = result.filtered_catalogue
    return {
        "success": result.success,
        "error": result.error,
        "used_template": result.used_template,
        "used_panic_mode": result.used_panic_mode,
        "used_generative": result.used_generative,
        "estimated_tokens_used": result.tokens_used,
        "estimated_tokens_saved": result.tokens_saved,
        "catalogue": (
            None
            if catalogue is None
            else {
                "tool_count": catalogue.tool_count,
                "token_estimate": catalogue.token_estimate,
                "domains": catalogue.domains_included,
                "categories": catalogue.categories_included,
                "panic_mode": catalogue.is_panic_mode,
                # The manifests themselves are in the planner's prompt, shown with its call.
                "tools": [tool.get("name") for tool in catalogue.tools],
            }
        ),
    }


def node_value(value: object) -> object:
    """Project this domain's typed contracts; any other object stays for the safe projector."""
    if isinstance(value, PlanningResult):
        return _planning(value)
    declared = _declared_fields(value)
    return value if declared is None else declared
