"""The plan's chained values the guard would refuse, found BEFORE execution.

ADR-335 amendment 2026-12-06, ADR-346. The runtime guard refuses a chained card
field whose meaning the ontology does not relate to what the consuming parameter
accepts, and in the pipeline a refused step is a lost answer. A plan-caused failure
is caught before execution instead: this module applies the guard's own rule
(``chained_field_admitted``) to the plan's plain references, and names, for each
refusal, the references from the same source step that WOULD pass — the exact
linking hints the planner is given (``generate_jinja2_suggestions``). The routing
reads it to send such a plan to validation; the semantic validator reads it to
reject and re-plan. The guard stays the last net.
"""

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from src.core.config import get_settings
from src.core.constants import FOR_EACH_ITEM_REF
from src.domains.agents.orchestration.for_each_utils import (
    item_reference_parameters,
    parse_for_each_reference,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.validation_models import (
    CriticalityLevel,
    SemanticIssueType,
    SemanticValidationResult,
    programmatic_rejection,
)
from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.semantic.expansion_service import generate_jinja2_suggestions
from src.domains.agents.semantic.manifest_semantics import available_manifest, available_manifests
from src.domains.agents.semantic.reference_sites import ReferenceSite, reference_site_leaves
from src.domains.agents.semantic.site_meaning import (
    card_alternatives,
    site_admitted,
    written_leaves,
)
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_semantic_links import semantic_link_refusals_total

logger = get_logger(__name__)


@dataclass(frozen=True)
class UnadmittedLink:
    """One plan reference the guard would refuse, and the references that would pass.

    Attributes:
        step_id: The consuming step.
        parameter_path: The consuming parameter's path (``location``).
        reference: The plan's reference, canonical (``$steps.step_1.events[0].location``,
            ``$context.contacts[0].name``, ``$item.location`` in a FOR_EACH step).
        source: What the reference reads: a step id, or a card of the conversation.
        alternatives: The references to the same source the guard admits.
        unread_item: A FOR_EACH step reading nothing of the item it iterates, whose
            item holds a field this parameter's role admits (``alternatives``).
    """

    step_id: str
    parameter_path: str
    reference: str
    source: str
    alternatives: tuple[str, ...]
    unread_item: bool = False


def _native_consumer(step: ExecutionStep) -> ToolManifest | None:
    """The native manifest of a tool step: the guard never judges MCP."""
    if step.step_type != StepType.TOOL or not step.tool_name:
        return None
    consumer = available_manifest(step.tool_name)
    return consumer if consumer is not None and consumer.mcp_origin is None else None


def _alternatives(
    consumer: ToolManifest,
    path: str,
    site: ReferenceSite,
    tools: Mapping[str, str],
    leaf: ParameterSchema,
) -> tuple[str, ...]:
    """The references to the same source the guard would admit, the planner's own hints."""
    limit = get_settings().semantic_linking_max_suggestions
    if site.origin == "context":
        return card_alternatives(leaf, site, available_manifests(), limit)
    hints = generate_jinja2_suggestions(
        consumer.name, path, [site.head], limit, step_tool_mapping={site.head: tools[site.head]}
    )
    return tuple(hints)


def _item_written(text: str, base: str | None) -> str:
    """A FOR_EACH item's concrete reference as its step writes it (``$item.x``)."""
    return FOR_EACH_ITEM_REF + text[len(base) :] if base and text.startswith(base) else text


def _step_links(step: ExecutionStep, tools: Mapping[str, str]) -> Iterator[UnadmittedLink]:
    """The refused references of one tool step, judged as the guard will judge them.

    A FOR_EACH step is judged on its first item: ``$item.x`` reads the iterated list's
    ``[0].x``, the reference the guard will select for every item.
    """
    consumer = _native_consumer(step) if step.parameters else None
    if consumer is None:
        return
    items = item_reference_parameters(step.parameters, step.for_each, 0) if step.for_each else None
    parameters = items if items is not None else step.parameters
    base = _iterated_base(step.for_each) if items is not None else None
    leaves = written_leaves(consumer, parameters)
    for path, site in reference_site_leaves(parameters):
        leaf = leaves.get(path)
        if leaf is None or leaf.semantic_role is None:
            continue
        # True, or None when what the site reads is only known at execution (items[N]).
        if site_admitted(leaf, site, step_tools=tools) is not False:
            continue
        yield UnadmittedLink(
            step.step_id,
            path,
            _item_written(site.reference, base),
            site.head if site.origin == "steps" else site.reference,
            tuple(
                _item_written(text, base)
                for text in _alternatives(consumer, path, site, tools, leaf)
            ),
        )


def _unread_item_links(step: ExecutionStep, tools: Mapping[str, str]) -> Iterator[UnadmittedLink]:
    """A FOR_EACH parameter the item could feed, left to the same value for every item.

    Measured on the real replay (2026-12-06): « the weather for each of my
    meetings » planned ``location=""`` over the events, or read only each event's
    date — the person's own position, once per event, silently. A role-bearing
    parameter is named when the iterated item holds a field its role admits and
    the parameter takes one value for all items: the step reads nothing of the
    item, or leaves the parameter to the role's implicit subject (``empty_means``).
    A value the plan wrote while reading the item elsewhere (« in Lyon, at each
    meeting's hour ») is the request's, and is left alone.
    """
    consumer = _native_consumer(step) if step.for_each else None
    base = _iterated_base(step.for_each)
    if consumer is None or base is None or base.split(".")[1] not in tools:
        return
    reads_item = FOR_EACH_ITEM_REF in json.dumps(step.parameters, default=str)
    for parameter in consumer.parameters:
        written = step.parameters.get(parameter.name)
        if not _one_value_for_all(parameter, written, reads_item=reads_item):
            continue
        alternatives = _item_fields(consumer, parameter, base, tools)
        if alternatives:
            yield UnadmittedLink(
                step.step_id,
                parameter.name,
                written if isinstance(written, str) else "",
                base.split(".")[1],
                alternatives,
                unread_item=True,
            )


def _one_value_for_all(parameter: ParameterSchema, written: object, *, reads_item: bool) -> bool:
    """Whether a role-bearing parameter takes the same value for every item."""
    role = parameter.semantic_role
    if role is None:
        return False
    left_implicit = role.empty_means is not None and not str(written or "").strip()
    return not reads_item or left_implicit


def _item_fields(
    consumer: ToolManifest, parameter: ParameterSchema, base: str, tools: Mapping[str, str]
) -> tuple[str, ...]:
    """The item's fields the parameter's role admits, written ``$item.<field>``."""
    source = base.split(".")[1]
    hints = generate_jinja2_suggestions(
        consumer.name,
        parameter.name,
        [source],
        get_settings().semantic_linking_max_suggestions,
        step_tool_mapping={source: tools[source]},
    )
    return tuple(_item_written(hint, base) for hint in hints if hint.startswith(base))


def _iterated_base(for_each: str | None) -> str | None:
    step_id, field_path = parse_for_each_reference(for_each or "")
    return f"$steps.{step_id}.{field_path}[0]" if step_id and field_path else None


def unadmitted_links(plan: ExecutionPlan) -> tuple[UnadmittedLink, ...]:
    """Every chained value of ``plan`` the guard would refuse for its meaning.

    Every form the executor resolves is read (``reference_sites.value_sites``:
    whole, selected, comma-joined, embedded and templated references, ``$item`` in a
    FOR_EACH step); an ``items[N]`` site is left to execution, where the registry
    says which card it reads. A FOR_EACH parameter its item could feed, left to one
    value for every item, is named with the item fields that pass.

    Args:
        plan: The plan as the planner wrote it, before any interpolation.

    Returns:
        The refused references, in plan order; empty when every chain passes.
    """
    tools = plan.step_tools()
    return tuple(
        link
        for step in plan.steps
        for found in (_step_links(step, tools), _unread_item_links(step, tools))
        for link in found
    )


def _finding(link: UnadmittedLink, lines: Mapping[str, str]) -> str:
    """One refused reference, with what to chain instead — technical English for the replan."""
    target = f"{link.step_id}.{link.parameter_path}"
    if link.unread_item:
        return lines["unread_item_finding"].format(
            target=target, source=link.source, alternatives=", ".join(link.alternatives)
        )
    if link.alternatives:
        return lines["unadmitted_link_finding"].format(
            target=target, reference=link.reference, alternatives=", ".join(link.alternatives)
        )
    return lines["unadmitted_link_finding_none"].format(
        target=target, reference=link.reference, source=link.source
    )


def unadmitted_link_rejection(
    plan: ExecutionPlan, lines: Mapping[str, str], started_at: float
) -> SemanticValidationResult | None:
    """The deterministic verdict on a plan chaining a value the guard would refuse.

    Args:
        plan: The plan to check.
        lines: The semantic validator's verdict lines (``semantic_validator_lines``).
        started_at: ``time.time()`` at validation entry.

    Returns:
        A rejection routed to auto-replan, or None when every chain passes.
    """
    links = unadmitted_links(plan)
    if not links:
        return None
    semantic_link_refusals_total.labels(door="pre_execution").inc(len(links))
    # Counts only: a reference is the plan's own text, and an alternative too.
    logger.warning(
        "semantic_validation_unadmitted_link",
        link_count=len(links),
        with_alternatives=sum(bool(link.alternatives) for link in links),
        step_count=len(plan.steps),
    )
    return programmatic_rejection(
        SemanticIssueType.WRONG_PARAMETERS,
        lines["unadmitted_link_description"].format(
            findings="; ".join(_finding(link, lines) for link in links)
        ),
        lines["unadmitted_link_fix"],
        CriticalityLevel.HIGH,
        started_at,
    )
