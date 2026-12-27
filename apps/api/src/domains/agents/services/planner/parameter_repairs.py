"""Repairing what a plan writes in a form its tool refuses, when nothing of it is in doubt.

The three repairs are made when the plan is built and before it is validated, beside the
numeric bounds (``parameter_bounds``) and under the same doctrine (ADR-184): what is
mechanically repairable is repaired, logged and counted, never reported as a defect.

**A reference to an array, wrapped in an array.** A parameter that takes an array of plain
values is given, in a plan, an array of scalar references (``["$steps.lookup.emails[0].from"]``)
or ONE reference to a result that is already an array (``$steps.listing.document_ids``). The
planner is told to wrap a scalar reference, and wraps the array reference too:
``["$steps.listing.document_ids"]`` resolves to an array holding an array, which the tool
refuses. Measured 2026-12-24 on the application's own planner, two plans of two: the chain
that lists documents, transcribes them and builds a page on the dataset lost its
transcription, and its page, to that. The reference names the very array the parameter takes:
it is unwrapped. What is left as written, because repairing it would decide something for the
planner: an array of several items (which arrays to join, in what order), a parameter whose
items may themselves be arrays or objects (one wrapped reference is then one item), and a
parameter that does not say what its items are.

**A null for « not provided ».** ``"filename": null`` on an optional parameter that takes a
string, an integer or a boolean is refused by its tool, and the step with it, where leaving the
parameter out gives the tool its default (census of 2026-12-25: 110 parameters of 63 tools
refuse one). It is left out. What stays as written: the null of a REQUIRED parameter, a
planning fault the validator reports; the null of an MCP tool, whose adapter leaves it out
itself and keeps it where the server says it reads one (``mcp/utils.drop_none_values``). A
null a REFERENCE resolves to is no concern of this module: the plan counted on a value it did
not get, and a tool left to its default would answer about something else (the weather of the
place the person is in, for an event that names none).

**A step's own field, in another form.** ``"depends_on": "step_1"``, ``"for_each_max": "all"``,
a number for an id: the step refuses it, and one step refused is the whole plan lost
(2026-12-25: nineteen such forms of twenty-four played). What says a number, a name or an
order in another form is read (:func:`step_as_written`); an optional number that says none is
left to its default. What stays refused: an order that cannot be read, since a step run before
what it waits for may act too early, and a name no reference could name.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final, Protocol

from src.core.constants import FOR_EACH_DELAY_MAX_MS
from src.domains.agents.orchestration.plan_schemas import ExecutionStep
from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.semantic.reference_sites import plain_reference, split_step_reference
from src.domains.agents.semantic.source_grounding import declared_output
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_agents import planner_parameter_repairs

logger = get_logger(__name__)

_ARRAY: Final = "array"
#: The item types of an array of plain values. An item that may be an array or an object
#: is left alone: a reference wrapped once may be exactly one such item.
_PLAIN_ITEMS: Final = frozenset({"string", "integer", "number", "boolean"})


def _whole(written: object) -> int | None:
    """The whole number a field says, as a number or as a text; None when it says none."""
    if isinstance(written, str):
        try:
            written = float(written)
        except ValueError:
            return None
    if isinstance(written, float) and written.is_integer():
        return int(written)
    return written if type(written) is int else None


def _at_least_one(written: object) -> int | None:
    """A count or a time: a whole number from one up, None for anything else."""
    number = _whole(written)
    return number if number is not None and number > 0 else None


def _spacing(written: object) -> int:
    """The wait between two items of a loop, held to what a step takes; 0 for none said."""
    return min(max(_whole(written) or 0, 0), FOR_EACH_DELAY_MAX_MS)


def _name(written: object) -> object:
    """A step's name: a number is a name; what is neither is left for the step to refuse."""
    return str(written) if type(written) is int else written


def _names(written: object) -> object:
    """The steps a step waits for: one name is a list of one, a blank names none."""
    if isinstance(written, str):
        written = written.split(",")
    elif written is None or type(written) is int:
        written = [written]
    if not isinstance(written, list):
        return written
    names = [name.strip() if isinstance(name, str) else name for name in written]
    return [_name(name) for name in names if name not in (None, "")]


def _named_values(written: object) -> object:
    """What a step hands its tool: nothing said is nothing handed."""
    return {} if written is None else written


#: How each of a step's own fields is read, whatever form the plan wrote it in; the value of
#: one it left out is what the form makes of nothing (None).
_READ_AS: Final[Mapping[str, Callable[[object], object]]] = {
    "id": _name,
    "parameters": _named_values,
    "depends_on": _names,
    "timeout_seconds": _at_least_one,
    "for_each_max": _at_least_one,
    "delay_between_items_ms": _spacing,
}


def step_as_written(fields: Mapping[str, Any]) -> dict[str, Any]:
    """A step's own fields, each in the form a step takes.

    Args:
        fields: Fields of a step as the plan wrote them, its own or those of its loop it
            misplaced among its tool's parameters.

    Returns:
        The same fields, and those of ``_READ_AS`` it left out: what says a number, a name or
        an order in another form is read, an optional number that says none is None (a wait,
        zero), anything else is left as written.
    """
    read = {**fields, **{name: form(fields.get(name)) for name, form in _READ_AS.items()}}
    # Nothing said (null, a blank, a zero) is no repair: the field was left empty.
    repaired = sorted(name for name, value in fields.items() if value and read[name] != value)
    if repaired:
        _count("step_field", repaired, step_id=read.get("id"), tool_name=fields.get("tool_name"))
    return read


class _ManifestSource(Protocol):
    """The one capability this module needs of the turn's manifests."""

    def get_tool_manifest(self, name: str) -> ToolManifest: ...


def _manifest(registry: _ManifestSource, tool_name: str | None) -> ToolManifest | None:
    """A tool's manifest, or None for a step of no tool or of a tool the source does not know."""
    if not tool_name:
        return None
    try:
        return registry.get_tool_manifest(tool_name)
    except Exception as error:
        # Not worth a turn: the plan goes to the validator as the model wrote it.
        logger.debug(
            "planner_parameter_repairs_skipped",
            tool_name=tool_name,
            error_type=type(error).__name__,
        )
        return None


def _takes_plain_values(parameter: ParameterSchema) -> bool:
    """Whether a parameter says it takes an array whose items are plain values."""
    items = (parameter.schema or {}).get("items")
    return (
        parameter.type == _ARRAY and isinstance(items, dict) and items.get("type") in _PLAIN_ITEMS
    )


def _wrapped_array(
    written: object, tools: Mapping[str, str | None], registry: _ManifestSource
) -> str | None:
    """The reference an array wraps, when it is alone in it and reads a result declared an array.

    Args:
        written: The parameter's value as the plan wrote it.
        tools: Each step's tool, by step id.
        registry: The turn's manifests.

    Returns:
        The reference, in its canonical spelling; None for anything else.
    """
    if not isinstance(written, list) or len(written) != 1:
        return None
    reference = plain_reference(written[0])
    located = split_step_reference(reference) if reference is not None else None
    if reference is None or located is None:
        return None
    producer = _manifest(registry, tools.get(located[0]))
    read = declared_output(producer, located[1]) if producer is not None else None
    return reference if read is not None and read.type == _ARRAY else None


def _omitted(step: ExecutionStep, consumer: ToolManifest) -> frozenset[str]:
    """The optional parameters of a native tool the step writes as null."""
    if consumer.mcp_origin is not None:
        return frozenset()
    return frozenset(
        parameter.name
        for parameter in consumer.parameters
        if not parameter.required
        and parameter.name in step.parameters
        and step.parameters[parameter.name] is None
    )


def _count(repair: str, names: Sequence[str], *, step_id: object, tool_name: object) -> None:
    """Log and count one repair of a step: a repair is never silent, and says names alone.

    Logged at INFO: what is mechanically repairable is repaired, logged and counted,
    never reported as a defect (module doctrine, ADR-184); the counter measures it.
    """
    logger.info(
        "planner_parameters_repaired",
        step_id=step_id,
        tool_name=tool_name,
        repair=repair,
        param_names=names,
    )
    planner_parameter_repairs.labels(repair=repair).inc(len(names))


def repair_parameters(steps: Sequence[ExecutionStep], registry: _ManifestSource) -> None:
    """Repair, in every step of a plan, the parameters written in a form their tool refuses.

    Args:
        steps: The steps of the plan being built; a repaired step is given new parameters,
            the mapping the planner wrote is never changed in place.
        registry: The turn's manifests (``manifest_resolution.TURN_MANIFESTS``); any object
            exposing ``get_tool_manifest`` serves.
    """
    tools = {step.step_id: step.tool_name for step in steps}
    for step in steps:
        consumer = _manifest(registry, step.tool_name)
        if consumer is None:
            continue
        unwrapped = {
            parameter.name: reference
            for parameter in consumer.parameters
            if _takes_plain_values(parameter)
            and (reference := _wrapped_array(step.parameters.get(parameter.name), tools, registry))
        }
        omitted = _omitted(step, consumer)
        for repair, names in (("wrapped_array", unwrapped), ("null_omitted", omitted)):
            if names:
                _count(repair, sorted(names), step_id=step.step_id, tool_name=step.tool_name)
        if unwrapped or omitted:
            step.parameters = {
                name: unwrapped.get(name, value)
                for name, value in step.parameters.items()
                if name not in omitted
            }


__all__ = ["repair_parameters", "step_as_written"]
