"""What is offered, what is checked before execution and what is admitted agree.

ADR-335 amendment 2026-12-06. For every native role-bearing parameter and every
card field of every native tool, three doors give one verdict for the same reason:
the static rule (``chained_output_admitted``, read by the linking hints and the
dependency examples), the pre-execution check on a real plan (``unadmitted_links``)
and the runtime guard on a real card with a real read proof, which refuses for the
meaning (``unrelated_source``) exactly what the other two refuse. And every
reference the planner is offered, as a hint or as an example, is admitted. Before
this, the planner was offered ``locations[0].formatted_address`` and the guard
refused it every morning; a new field, entity or role that splits the doors fails
here.
"""

import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.data_registry.card_keys import REGISTRY_TYPE_TO_KEY
from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.orchestration.plan_link_check import unadmitted_links
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.registry import AgentRegistry
from src.domains.agents.registry.catalogue import OutputFieldSchema, ParameterSchema, ToolManifest
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.registry.value_contracts import accepted_value_types
from src.domains.agents.semantic.expansion_service import (
    generate_jinja2_suggestions,
    generate_semantic_dependencies_for_prompt,
)
from src.domains.agents.semantic.ontology_links import loaded_ontology
from src.domains.agents.semantic.plan_proof_scope import (
    ProofWindow,
    plan_proof_config,
    record_registry_proofs,
)
from src.domains.agents.semantic.proof_state import ProofClock
from src.domains.agents.semantic.reference_bindings import config_with_resolved_bindings
from src.domains.agents.semantic.semantic_type import is_semantic_pivot
from src.domains.agents.semantic.source_freshness import selected_source_violation
from src.domains.agents.semantic.source_grounding import (
    card_field_path,
    card_path_admitted,
    chained_field_admitted,
    chained_output_admitted,
    declared_output,
)
from src.domains.agents.semantic.value_bindings import binding_scope_from_config

pytestmark = pytest.mark.unit

ACCOUNT = "agreement-account"
VALUE = "value read"
_ARRAY = re.compile(r"\[\]")
_INDEX = re.compile(r"\[\d+\]")


@pytest.fixture(scope="module")
def catalogue() -> Iterator[list[ToolManifest]]:
    registry = AgentRegistry(checkpointer=None, store=None)
    initialize_catalogue(registry)
    manifests = [manifest for manifest in registry.list_tool_manifests() if not manifest.mcp_origin]
    token = request_tool_manifests_ctx.set(manifests)
    try:
        yield manifests
    finally:
        request_tool_manifests_ctx.reset(token)


def _consumers(manifests: list[ToolManifest]) -> list[tuple[ToolManifest, ParameterSchema]]:
    """One consumer per distinct role-bearing parameter contract."""
    seen: set[tuple[object, object]] = set()
    found: list[tuple[ToolManifest, ParameterSchema]] = []
    for manifest in manifests:
        for parameter in manifest.parameters:
            signature = (parameter.semantic_role, parameter.semantic_type)
            if parameter.semantic_role is not None and signature not in seen:
                seen.add(signature)
                found.append((manifest, parameter))
    return found


def _payload(parts: tuple[str, ...]) -> object:
    """The smallest payload holding ``VALUE`` at a card field path (``addresses[]``/``city``)."""
    if not parts:
        return VALUE
    name, is_array = parts[0].removesuffix("[]"), parts[0].endswith("[]")
    child = _payload(parts[1:])
    return {name: [child] if is_array else child}


def _located(output: OutputFieldSchema) -> tuple[RegistryItemType, tuple[str, ...]]:
    located = card_field_path(output)
    assert located is not None
    return located


def _reference(kind: RegistryItemType, parts: tuple[str, ...]) -> str:
    """The plain reference a plan writes to read a card field from step ``read``."""
    return f"$steps.read.{REGISTRY_TYPE_TO_KEY[kind]}[0].{_ARRAY.sub('[0]', '.'.join(parts))}"


def _runtime_verdict(
    consumer: ToolManifest,
    parameter: ParameterSchema,
    producer: ToolManifest,
    field: tuple[RegistryItemType, tuple[str, ...]],
) -> str | None:
    """Chain a card field into ``parameter`` on a real card; the real guard's refusal kind."""
    kind, parts = field
    key = REGISTRY_TYPE_TO_KEY[kind]
    payload = _payload(parts)
    assert isinstance(payload, dict)
    card_id = f"{kind.value.lower()}_agreement"
    card: dict[str, object] = {
        "id": card_id,
        "type": kind.value,
        "payload": payload,
        "meta": {
            "tool_name": producer.name,
            "source": "agreement",
            "timestamp": datetime.now(UTC).isoformat(),
        },
    }
    clock = ProofClock(valid_after=None, revision=None, active=0, proofs={})
    window = ProofWindow(clock, ACCOUNT, source_tool=producer.name)
    window.begin_read()
    record_registry_proofs(window, {card_id: card}, result={"success": True})
    config: RunnableConfig = {
        "metadata": {"user_id": ACCOUNT},
        "configurable": {"semantic_registry_proofs": clock["proofs"]},
    }
    bound = config_with_resolved_bindings(
        config,
        tool_name=consumer.name,
        original_arguments={parameter.name: _reference(kind, parts)},
        resolved_arguments={parameter.name: VALUE},
        completed_steps={"read": {key: [{**payload, "_registry_id": card_id}]}},
        context={},
        registry={card_id: card},
    )
    violation = selected_source_violation(
        consumer.name, {parameter.name: VALUE}, bound, binding_scope_from_config(bound)
    )
    return None if violation is None else violation.value_kind


def _runtime_admits(
    consumer: ToolManifest,
    parameter: ParameterSchema,
    producer: ToolManifest,
    output: OutputFieldSchema,
) -> bool:
    return _runtime_verdict(consumer, parameter, producer, _located(output)) is None


def _admitted_before_execution(
    consumer: ToolManifest,
    parameter: ParameterSchema,
    producer: ToolManifest,
    reference: str,
) -> bool:
    """The pre-execution check's verdict on the plan a planner writes for this chain."""
    plan = ExecutionPlan(
        plan_id="agreement",
        user_id=ACCOUNT,
        steps=[
            ExecutionStep(
                step_id="read",
                step_type=StepType.TOOL,
                agent_name=producer.agent,
                tool_name=producer.name,
                parameters={},
            ),
            ExecutionStep(
                step_id="use",
                step_type=StepType.TOOL,
                agent_name=consumer.agent,
                tool_name=consumer.name,
                parameters={parameter.name: reference},
                depends_on=["read"],
            ),
        ],
    )
    return not unadmitted_links(plan)


def test_the_three_doors_agree_on_every_card_field_for_the_same_reason(
    catalogue: list[ToolManifest],
) -> None:
    consumers = _consumers(catalogue)
    assert consumers, "no role-bearing consumer: the agreement would hold for nothing"
    judged = refused = 0
    disagreements: list[str] = []
    for consumer, parameter in consumers:
        for producer in catalogue:
            for output in producer.outputs:
                if not output.semantic_type or card_field_path(output) is None:
                    continue
                judged += 1
                static = chained_output_admitted(parameter, output, producer)
                refused += not static
                verdicts = (
                    _admitted_before_execution(
                        consumer, parameter, producer, _reference(*_located(output))
                    ),
                    _runtime_verdict(consumer, parameter, producer, _located(output)),
                )
                if verdicts != (static, None if static else "unrelated_source"):
                    disagreements.append(
                        f"{consumer.name}.{parameter.name} <- {producer.name}:{output.path} "
                        f"static={static} before/runtime={verdicts}"
                    )
    assert judged > 100, f"only {judged} pairs judged: the census lost the catalogue"
    assert 0 < refused < judged, "one verdict for every pair would prove no rule"
    assert disagreements == []


def _unselected_verdict(
    consumer: ToolManifest,
    parameter: ParameterSchema,
    reference: str,
    *,
    completed_steps: dict[str, object] | None = None,
    context: dict[str, object] | None = None,
    step_tools: dict[str, str] | None = None,
) -> str | None:
    """The real guard's refusal kind on a value no card selection holds."""
    config = plan_proof_config({"metadata": {"user_id": ACCOUNT}}, step_tools=step_tools or {})
    bound = config_with_resolved_bindings(
        config,
        tool_name=consumer.name,
        original_arguments={parameter.name: reference},
        resolved_arguments={parameter.name: VALUE},
        completed_steps=completed_steps or {},
        context=context or {},
        registry={},
    )
    violation = selected_source_violation(
        consumer.name, {parameter.name: VALUE}, bound, binding_scope_from_config(bound)
    )
    return None if violation is None else violation.value_kind


def _value_outputs(manifest: ToolManifest) -> Iterator[OutputFieldSchema]:
    """Typed outputs holding a value (a class-typed container is an annotation)."""
    ontology = loaded_ontology()
    for output in manifest.outputs:
        semantic = output.semantic_type
        definition = ontology.get(semantic) if semantic else None
        if semantic and is_semantic_pivot(semantic) and not (definition and definition.properties):
            yield output


def test_the_three_doors_agree_on_every_structured_copy(catalogue: list[ToolManifest]) -> None:
    """A copy is no card: the guard judges it by its class, as the rule and the check do."""
    judged = admitted = 0
    disagreements: list[str] = []
    for consumer, parameter in _consumers(catalogue):
        for producer in catalogue:
            for output in _value_outputs(producer):
                if card_field_path(output) is not None:
                    continue
                judged += 1
                static = chained_output_admitted(parameter, output, producer)
                admitted += static
                # An array of values is read item by item: its annotation describes them.
                item = "[0]" if output.type == "array" else ""
                reference = "$steps.read." + output.path.replace("[]", "[0]") + item
                payload = _payload(tuple(output.path.split(".")))
                verdicts = (
                    _admitted_before_execution(consumer, parameter, producer, reference),
                    _unselected_verdict(
                        consumer,
                        parameter,
                        reference,
                        completed_steps={"read": payload},
                        step_tools={"read": producer.name},
                    ),
                )
                if verdicts != (static, None if static else "unrelated_source"):
                    disagreements.append(f"{producer.name}:{output.path} {static} {verdicts}")
    assert judged > 50 and 0 < admitted < judged, (judged, admitted)
    assert disagreements == []


def test_the_three_doors_agree_on_every_card_of_an_earlier_turn(
    catalogue: list[ToolManifest],
) -> None:
    """A card of an earlier turn carries no producer: every declaration of its field speaks."""
    judged = admitted = 0
    disagreements: list[str] = []
    for consumer, parameter in _consumers(catalogue):
        for producer in catalogue:
            for output in _value_outputs(producer):
                located = card_field_path(output)
                if located is None:
                    continue
                key = REGISTRY_TYPE_TO_KEY[located[0]]
                field = _ARRAY.sub("[0]", ".".join(located[1]))
                judged += 1
                static = card_path_admitted(parameter, key, field, catalogue)
                admitted += static
                reference = f"$context.{key}[0].{field}"
                verdicts = (
                    _admitted_before_execution(consumer, parameter, producer, reference),
                    _unselected_verdict(
                        consumer, parameter, reference, context={key: [_payload(located[1])]}
                    ),
                )
                if verdicts != (static, None if static else "unrelated_source"):
                    disagreements.append(f"{reference} {static} {verdicts}")
    assert judged > 100 and 0 < admitted < judged, (judged, admitted)
    assert disagreements == []


def test_an_undeclared_card_field_is_refused_by_the_three_doors(
    catalogue: list[ToolManifest],
) -> None:
    """A field the manifest does not declare has no type, so no relation, on any card.

    The planner may write a path it was never offered (a contact's
    ``names[0].displayName`` as a place): the guard observes declared fields only
    and refuses it for its meaning, so the static rule and the check must too.
    """
    consumers = _consumers(catalogue)
    probed: set[RegistryItemType] = set()
    disagreements: list[str] = []
    for producer in catalogue:
        kinds = {_located(o)[0] for o in producer.outputs if card_field_path(o) is not None}
        for kind in kinds - probed:
            probed.add(kind)
            field = (kind, ("undeclared_probe",))
            reference = _reference(*field)
            for consumer, parameter in consumers:
                path = reference.removeprefix("$steps.read.")
                verdicts = (
                    chained_field_admitted(parameter, producer, path),
                    _admitted_before_execution(consumer, parameter, producer, reference),
                    _runtime_verdict(consumer, parameter, producer, field),
                )
                if verdicts != (False, False, "unrelated_source"):
                    disagreements.append(f"{producer.name}:{reference} {verdicts}")
    assert len(probed) > 5, f"only {len(probed)} card kinds probed"
    assert disagreements == []


def test_every_reference_the_planner_is_offered_is_admitted(
    catalogue: list[ToolManifest],
) -> None:
    offered = 0
    refused: list[str] = []
    by_name = {manifest.name: manifest for manifest in catalogue}
    for consumer, parameter in _consumers(catalogue):
        for producer in catalogue:
            hints = generate_jinja2_suggestions(
                consumer.name,
                parameter.name,
                ["read"],
                20,
                step_tool_mapping={"read": producer.name},
            )
            for hint in hints:
                offered += 1
                reference = json.loads(hint)[0] if hint.startswith("[") else hint
                # The product's own lookup: an index on a declared array reads an item.
                found = declared_output(
                    by_name[producer.name], reference.removeprefix("$steps.read.")
                )
                assert found is not None, f"{hint} names no declared output"
                output = found
                if card_field_path(output) is not None and not _runtime_admits(
                    consumer, parameter, producer, output
                ):
                    refused.append(f"{consumer.name}.{parameter.name} <- {hint}")
    assert offered > 0, "no hint offered: the property would hold for nothing"
    assert refused == []


def _example_output(manifest: ToolManifest, path: str) -> OutputFieldSchema:
    """The output an example path names; a whole array is cited as its first item."""
    declared = _INDEX.sub("[]", path)
    for output in manifest.outputs:
        if output.path == declared or (output.type == "array" and f"{output.path}[]" == declared):
            return output
    raise AssertionError(f"{manifest.name}: {path} names no declared output")


def test_every_dependency_example_is_admitted_whatever_the_offered_catalogue(
    catalogue: list[ToolManifest],
) -> None:
    """The « dependencies » section teaches by example: each one must pass the guard.

    Each producer is offered alone beside the role-bearing consumers, the narrow
    catalogues a selected turn sees — on the whole catalogue the first example of
    a type can hide a refused one behind it (measured: weather's ``location.name``).
    """
    consumers = [
        manifest for manifest in catalogue if any(p.semantic_role for p in manifest.parameters)
    ]
    by_step = {manifest.name.replace("_tool", ""): manifest for manifest in catalogue}
    examples = 0
    refused: list[str] = []
    for producer in catalogue:
        offered = [producer, *(consumer for consumer in consumers if consumer is not producer)]
        domains = sorted({manifest.agent.removesuffix("_agent") for manifest in offered})
        text = generate_semantic_dependencies_for_prompt(domains, manifests=offered)
        for step, path in re.findall(r"Reference: \$steps\.([^.\s]+)\.(\S+)", text):
            examples += 1
            source = by_step[step]
            output = _example_output(source, path)
            if card_field_path(output) is None:
                continue
            for consumer, parameter in _consumers(offered):
                role = parameter.semantic_role
                assert role is not None  # _consumers keeps role-bearing parameters only
                accepted = accepted_value_types(role, parameter.semantic_type)
                if output.semantic_type in accepted and not _runtime_admits(
                    consumer, parameter, source, output
                ):
                    refused.append(f"{consumer.name}.{parameter.name} <- {step}.{path}")
    assert examples > 0, "no example rendered: the property would hold for nothing"
    assert refused == []


def test_the_morning_chain_is_offered_and_admitted(catalogue: list[ToolManifest]) -> None:
    """The chain production refused four mornings out of five (2026-12-02 → 06)."""
    hints = generate_jinja2_suggestions(
        "get_current_weather_tool",
        "location",
        ["step_1"],
        20,
        step_tool_mapping={"step_1": "get_current_location_tool"},
    )
    assert "$steps.step_1.locations[0].formatted_address" in hints
    assert "$steps.step_1.locations[0].locality" in hints
