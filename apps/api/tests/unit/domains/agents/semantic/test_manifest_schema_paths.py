"""Behavioral contracts for references to actual nested semantic consumers."""

from dataclasses import asdict

import pytest

from src.domains.agents.registry.catalogue import OutputFieldSchema, ParameterSchema
from src.domains.agents.registry.semantic_schema_inventory import schema_fields
from src.domains.agents.registry.value_contracts import SemanticContractError, SemanticFieldRole
from src.domains.agents.semantic import manifest_semantics
from src.domains.agents.semantic.manifest_semantics import (
    parameter_reference,
    parameter_semantic_types,
)
from src.domains.agents.semantic.schema_paths import resolve_local_schema, schema_shape_matches

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "source,target",
    [("object", "string"), ("boolean", "string"), ("number", "integer"), ("string", "boolean")],
)
def test_reference_rejects_unproved_json_coercions(source: str, target: str) -> None:
    output = OutputFieldSchema("values[].value", source, "Observed value")
    parameter = ParameterSchema("value", target, True, "Actual consumer")
    assert parameter_reference("read", output, parameter) is None


def test_union_does_not_join_the_same_semantics_at_different_consumer_paths() -> None:
    parameter = ParameterSchema(
        "request",
        "object",
        True,
        "One of two distinct requests",
        schema={
            "anyOf": [
                {
                    "type": "object",
                    "properties": {name: {"type": "string", "x-semantic-type": "email_id"}},
                }
                for name in ("message_id", "thread_id")
            ]
        },
    )
    assert parameter_semantic_types(parameter) == set()


def test_reference_target_is_a_real_local_definition() -> None:
    parameter = ParameterSchema(
        "request",
        "object",
        True,
        "Read the selected message",
        schema={
            "$defs": {"Message": {"type": "string", "x-semantic-type": "email_id"}},
            "properties": {"message_id": {"$ref": "#/$defs/Message"}},
        },
    )
    assert parameter_semantic_types(parameter) == {"email_id"}


def test_singleton_reference_checks_the_actual_item_type() -> None:
    parameter = ParameterSchema(
        "values",
        "array",
        True,
        "Numeric values",
        schema={"type": "array", "items": {"type": "number"}},
    )
    output = OutputFieldSchema("values[].value", "boolean", "Boolean value")
    assert parameter_reference("read", output, parameter) is None


def _message_request() -> ParameterSchema:
    return ParameterSchema(
        "request",
        "object",
        True,
        "Message request",
        schema={
            "$defs": {"Message/Id": {"type": "string", "x-semantic-type": "email_id"}},
            "type": "object",
            "required": ["message_id"],
            "properties": {
                "message_id": {"$ref": "#/$defs/Message~1Id", "minLength": 1},
                "body_offset": {"type": "integer", "minimum": 0},
            },
        },
    )


def test_nested_reference_has_exact_consumer_path_shape_and_requiredness() -> None:
    parameter = _message_request()
    leaves = manifest_semantics.parameter_semantic_leaves(parameter)
    assert [(leaf.path, leaf.parameter.type, leaf.parameter.required) for leaf in leaves] == [
        ("request.message_id", "string", True)
    ]
    assert leaves[0].parameter.semantic_type == "email_id"
    assert leaves[0].parameter.schema == {
        "allOf": [{"type": "string", "x-semantic-type": "email_id"}, {"minLength": 1}]
    }
    assert parameter.schema is not None and "$ref" in parameter.schema["properties"]["message_id"]


def test_union_keeps_roles_distinct_until_its_discriminant_selects_a_branch() -> None:
    roles = [SemanticFieldRole("reference", entity_types=(name,)) for name in ("Email", "Event")]
    parameter = ParameterSchema(
        "request",
        "object",
        True,
        "Alternative",
        schema={
            "oneOf": [
                {
                    "type": "object",
                    "required": ["kind", "id"],
                    "properties": {
                        "kind": {"const": kind},
                        "id": {
                            "type": "string",
                            "x-semantic-type": "email_id",
                            "x-semantic-role": asdict(role),
                        },
                    },
                }
                for kind, role in zip(("email", "event"), roles, strict=True)
            ]
        },
    )
    assert manifest_semantics.parameter_semantic_leaves(parameter) == ()
    assert manifest_semantics.parameter_semantic_leaves(parameter, {"kind": "email"}) == ()
    leaves = manifest_semantics.parameter_semantic_leaves(
        parameter, {"kind": "email"}, partial=True
    )
    assert len(leaves) == 1 and leaves[0].path == "request.id"
    assert leaves[0].parameter.semantic_role == roles[0]


def test_absent_nullable_value_differs_from_explicit_null() -> None:
    parameter = ParameterSchema(
        "id",
        "string",
        True,
        "Optional id",
        schema={
            "anyOf": [
                {"type": "string", "x-semantic-type": "email_id"},
                {"type": "null"},
            ]
        },
    )
    leaves = manifest_semantics.parameter_semantic_leaves(parameter)
    assert len(leaves) == 1 and not leaves[0].parameter.required
    assert manifest_semantics.parameter_semantic_leaves(parameter, None) == ()


def test_tuple_items_keep_order_cardinality_and_concrete_positions() -> None:
    parameter = ParameterSchema(
        "values",
        "array",
        True,
        "Ordered values",
        schema={
            "type": "array",
            "minItems": 1,
            "prefixItems": [
                {"type": "string", "x-semantic-type": name} for name in ("person_name", "email_id")
            ],
            "items": {"type": "number", "x-semantic-type": "coordinate"},
        },
    )
    leaves = manifest_semantics.parameter_semantic_leaves(parameter)
    assert [(leaf.path, leaf.parameter.required) for leaf in leaves] == [
        ("values[0]", True),
        ("values[1]", False),
        ("values[]", False),
    ]
    actual = manifest_semantics.parameter_semantic_leaves(parameter, ["A", "B", 1.5, 2.5])
    assert [leaf.path for leaf in actual] == ["values[0]", "values[1]", "values[2]", "values[3]"]


@pytest.mark.parametrize(
    "schema",
    [
        {"$ref": "https://example.test/schema"},
        {"$ref": "#/$defs/Missing"},
        {"$ref": "#/$defs/Loop", "$defs": {"Loop": {"$ref": "#/$defs/Loop"}}},
    ],
)
def test_unresolvable_schema_is_refused_without_network(schema: dict[str, object]) -> None:
    with pytest.raises(SemanticContractError):
        resolve_local_schema(schema)


def test_reference_siblings_preserve_their_own_evaluation_context() -> None:
    resolved = resolve_local_schema(
        {
            "$defs": {"Closed": {"additionalProperties": False}},
            "$ref": "#/$defs/Closed",
            "properties": {"id": {"type": "string"}},
        }
    )
    assert isinstance(resolved, dict) and "allOf" in resolved
    branches = resolved["allOf"]
    assert isinstance(branches, list)
    assert branches[0] == {"additionalProperties": False}


def test_branch_discriminants_distinguish_boolean_from_integer() -> None:
    assert not schema_shape_matches({"const": 1}, True)
    assert not schema_shape_matches({"enum": [{"kind": 1}]}, {"kind": True})
    assert schema_shape_matches({"const": 1}, 1.0)


@pytest.mark.parametrize("value", [None, True, "not an object", 0, []])
def test_supplied_invalid_parent_does_not_invent_missing_descendants(value: object) -> None:
    assert (
        manifest_semantics.parameter_semantic_leaves(_message_request(), value, partial=True) == ()
    )


@pytest.mark.parametrize("value,accepted", [(True, False), (3.7, False), (5.0, True), (5, True)])
def test_array_shape_checks_actual_items_without_numeric_loss(
    value: object, accepted: bool
) -> None:
    schema = {"type": "array", "prefixItems": [{"const": "point"}], "items": {"type": "integer"}}
    assert schema_shape_matches(schema, ["point", value]) is accepted


def test_array_alternative_is_selected_by_the_actual_tuple_discriminant() -> None:
    parameter = ParameterSchema(
        "point",
        "array",
        True,
        "Tuple",
        schema={
            "oneOf": [
                {
                    "type": "array",
                    "prefixItems": [
                        {"const": kind},
                        {"type": "string", "x-semantic-type": semantic_type},
                    ],
                }
                for kind, semantic_type in (("email", "email_id"), ("person", "person_name"))
            ]
        },
    )
    assert manifest_semantics.parameter_semantic_leaves(parameter) == ()
    actual = manifest_semantics.parameter_semantic_leaves(parameter, ["email", "id"])
    assert len(actual) == 1 and actual[0].parameter.semantic_type == "email_id"


@pytest.mark.parametrize(
    "source,target,expected",
    [
        ("integer", "number", "$steps.read.value"),
        ("number", "integer", None),
        ("string", "string", "$steps.read.value"),
        ("array", "string", None),
    ],
)
def test_reference_json_compatibility_has_positive_controls(
    source: str, target: str, expected: str | None
) -> None:
    assert (
        parameter_reference(
            "read",
            OutputFieldSchema("value", source, "Source"),
            ParameterSchema("value", target, True, "Target"),
        )
        == expected
    )


@pytest.mark.parametrize(
    "minimum,maximum,expected", [(0, 1, True), (1, 1, True), (2, 3, False), (0, 0, False)]
)
def test_singleton_respects_actual_cardinality(minimum: int, maximum: int, expected: bool) -> None:
    parameter = ParameterSchema(
        "ids",
        "array",
        True,
        "IDs",
        schema={
            "type": "array",
            "minItems": minimum,
            "maxItems": maximum,
            "items": {"type": "number"},
        },
    )
    result = parameter_reference("read", OutputFieldSchema("id", "integer", "Source"), parameter)
    assert (result == '["$steps.read.id"]') is expected


def test_nullable_outputs_remain_conditional_read_suggestions() -> None:
    output = OutputFieldSchema("id", "string", "Nullable source", nullable=True)
    required = ParameterSchema("id", "string", True, "Required target")
    assert parameter_reference("read", output, required) == "$steps.read.id"
    nullable = ParameterSchema(
        "id",
        "string",
        True,
        "Nullable target",
        schema={"anyOf": [{"type": "string"}, {"type": "null"}]},
    )
    assert parameter_reference("read", output, nullable) == "$steps.read.id"
    array = ParameterSchema(
        "ids", "array", True, "Nullable items", schema={"type": "array", "items": nullable.schema}
    )
    assert parameter_reference("read", output, array) == '["$steps.read.id"]'
    assert (
        parameter_reference("read", OutputFieldSchema("id", "boolean", "Wrong source"), array)
        is None
    )


def test_allof_annotations_share_only_the_same_value_and_keep_constraints() -> None:
    role = SemanticFieldRole("reference", entity_types=("Email",))
    parameter = ParameterSchema(
        "request",
        "object",
        True,
        "Request",
        schema={
            "allOf": [
                {
                    "properties": {
                        "id": {"type": "string", "minLength": 2},
                        "sibling": {"type": "string"},
                    }
                },
                {
                    "required": ["id"],
                    "properties": {
                        "id": {"x-semantic-type": "email_id", "x-semantic-role": asdict(role)}
                    },
                },
            ]
        },
    )
    leaves = manifest_semantics.parameter_semantic_leaves(parameter)
    assert len(leaves) == 1 and leaves[0].path == "request.id"
    assert leaves[0].parameter.type == "string" and leaves[0].parameter.required
    assert leaves[0].parameter.semantic_role == role
    assert leaves[0].parameter.schema == {
        "allOf": [
            {"type": "string", "minLength": 2},
            {"x-semantic-type": "email_id", "x-semantic-role": asdict(role)},
        ]
    }


def test_contradictory_reference_annotations_are_not_silently_overwritten() -> None:
    parameter = ParameterSchema(
        "id",
        "string",
        True,
        "Id",
        schema={
            "$defs": {"Id": {"type": "string", "x-semantic-type": "email_id"}},
            "$ref": "#/$defs/Id",
            "x-semantic-type": "person_name",
        },
    )
    with pytest.raises(SemanticContractError, match="Conflicting"):
        manifest_semantics.parameter_semantic_leaves(parameter)


def test_unused_recursive_definition_is_inert_but_expansion_work_is_bounded() -> None:
    unused = {"type": "string", "$defs": {"Loop": {"$ref": "#/$defs/Loop"}}}
    assert resolve_local_schema(unused) == unused
    definitions: dict[str, object] = {"0": {"type": "string"}}
    for index in range(1, 16):
        definitions[str(index)] = {"allOf": [{"$ref": f"#/$defs/{index - 1}"}] * 2}
    with pytest.raises(SemanticContractError, match="structural limit"):
        resolve_local_schema({"$defs": definitions, "$ref": "#/$defs/15"})


def test_runtime_leaf_paths_agree_with_the_exhaustive_census() -> None:
    parameter = _message_request()
    leaves = manifest_semantics.parameter_semantic_leaves(parameter)
    census = schema_fields(parameter.schema, path=parameter.name)
    assert {leaf.path for leaf in leaves} <= {field.path for field in census if field.semantic_type}


def test_equal_coarse_type_does_not_merge_distinct_union_shapes() -> None:
    parameter = ParameterSchema(
        "value",
        "any",
        True,
        "Alternative",
        schema={
            "anyOf": [
                {"type": types, "x-semantic-type": "coordinate"}
                for types in (["number", "string"], ["boolean", "string"])
            ]
        },
    )
    assert manifest_semantics.parameter_semantic_leaves(parameter) == ()


@pytest.mark.parametrize(
    "schema",
    [
        {"anyOf": [{"type": "array", "minItems": 2}, {"type": "null"}]},
        {"allOf": [{"anyOf": [{"type": "array", "maxItems": 0}, {"type": "string"}]}]},
    ],
)
def test_singleton_cannot_evade_composed_cardinality(schema: dict[str, object]) -> None:
    parameter = ParameterSchema("values", "array", True, "Bounded array", schema=schema)
    assert (
        parameter_reference("read", OutputFieldSchema("id", "string", "Source"), parameter) is None
    )


@pytest.mark.parametrize(
    "schema", [{"items": False}, {"prefixItems": [False]}, {"items": {"not": True}}]
)
def test_singleton_cannot_supply_a_forbidden_position(schema: dict[str, object]) -> None:
    parameter = ParameterSchema(
        "values", "array", True, "No item accepted", schema={"type": "array", **schema}
    )
    assert (
        parameter_reference("read", OutputFieldSchema("id", "string", "Source"), parameter) is None
    )


@pytest.mark.parametrize(
    "schema", [{"anyOf": {}}, {"$dynamicRef": "#node"}, {"$recursiveRef": "#"}]
)
def test_unsupported_reference_or_malformed_composition_is_not_silently_ignored(
    schema: dict[str, object],
) -> None:
    with pytest.raises(SemanticContractError):
        resolve_local_schema(schema)


@pytest.mark.parametrize(
    "value,accepted",
    [
        ({"count": True}, False),
        ({"count": 3.7}, False),
        ({"count": 5.0}, True),
        ({"count": 5}, True),
    ],
)
def test_dictionary_shape_checks_the_declared_value_contract(
    value: dict[str, object], accepted: bool
) -> None:
    assert (
        schema_shape_matches({"type": "object", "additionalProperties": {"type": "integer"}}, value)
        is accepted
    )


def test_unbounded_pattern_matching_is_explicitly_outside_the_native_reader() -> None:
    schema = {"type": "object", "patternProperties": {"^(a+)+$": {"type": "integer"}}}
    with pytest.raises(SemanticContractError, match="Pattern-property"):
        resolve_local_schema(schema)
    with pytest.raises(SemanticContractError, match="Pattern-property"):
        schema_shape_matches(schema, {"a": 5})
    assert not schema_shape_matches({"type": "object"}, {1: "Not a JSON key"})


@pytest.mark.parametrize("target", [True, False])
def test_boolean_reference_targets_are_refused_not_lost(target: bool) -> None:
    schema = {"$defs": {"Flag": target}, "$ref": "#/$defs/Flag", "x-semantic-type": "email_id"}
    with pytest.raises(SemanticContractError, match="cannot be resolved"):
        resolve_local_schema(schema)
    with pytest.raises(SemanticContractError):
        schema_fields(schema, path="value")


def test_root_leaf_retains_the_manifest_type_when_schema_only_adds_constraints() -> None:
    parameter = ParameterSchema(
        "id", "string", True, "Id", semantic_type="email_id", schema={"minLength": 1}
    )
    (leaf,) = manifest_semantics.parameter_semantic_leaves(parameter)
    assert leaf.parameter.type == "string"
    assert (
        parameter_reference(
            "read", OutputFieldSchema("id", "boolean", "Wrong source"), leaf.parameter
        )
        is None
    )


def _conditional_request() -> ParameterSchema:
    return ParameterSchema(
        "request",
        "object",
        True,
        "Conditional request",
        schema={
            "type": "object",
            "properties": {"kind": {"type": "string"}},
            "if": {"properties": {"kind": {"const": "sms"}}},
            "then": {
                "required": ["id"],
                "properties": {"id": {"type": "string", "x-semantic-type": "sms_message_id"}},
            },
            "else": {"properties": {"id": {"type": "string", "x-semantic-type": "email_id"}}},
        },
    )


@pytest.mark.parametrize("kind,semantic_type", [("sms", "sms_message_id"), ("email", "email_id")])
def test_condition_selects_the_semantics_of_the_known_discriminant(
    kind: str, semantic_type: str
) -> None:
    leaves = manifest_semantics.parameter_semantic_leaves(
        _conditional_request(), {"kind": kind}, partial=True
    )
    assert [(leaf.path, leaf.parameter.semantic_type) for leaf in leaves] == [
        ("request.id", semantic_type)
    ]
    assert leaves[0].parameter.required is (kind == "sms")


def test_partial_object_never_selects_then_by_vacuous_absence() -> None:
    parameter = _conditional_request()
    assert manifest_semantics.parameter_semantic_leaves(parameter, {}, partial=True) == ()
    assert manifest_semantics.parameter_semantic_leaves(parameter) == ()
    complete = manifest_semantics.parameter_semantic_leaves(parameter, {})
    assert len(complete) == 1 and complete[0].parameter.semantic_type == "sms_message_id"


def test_structural_not_is_interpreted_without_publishing_its_annotations() -> None:
    schema = resolve_local_schema({"type": "string", "not": {"const": "sms"}})
    assert not schema_shape_matches(schema, "sms")
    assert schema_shape_matches(schema, "email")
    assert not schema_shape_matches({"not": True}, "anything")
    assert schema_shape_matches({"not": False}, "anything")


@pytest.mark.parametrize(
    "keyword",
    [
        "dependentSchemas",
        "dependencies",
        "contains",
        "unevaluatedProperties",
        "unevaluatedItems",
        "propertyNames",
        "contentSchema",
    ],
)
def test_an_unread_schema_position_is_refused_before_its_semantics_can_disappear(
    keyword: str,
) -> None:
    annotation = {"type": "string", "x-semantic-type": "sms_message_id"}
    child: object = (
        {"read": annotation} if keyword in {"dependentSchemas", "dependencies"} else annotation
    )
    with pytest.raises(SemanticContractError):
        resolve_local_schema({keyword: child})


def test_dictionary_shape_is_supported_but_unread_value_annotations_are_refused() -> None:
    structural = {"type": "object", "additionalProperties": {"type": "integer"}}
    assert resolve_local_schema(structural) == structural
    assert schema_shape_matches(structural, {"count": 3})
    for annotated in (
        {"type": "string", "x-semantic-type": "email_id"},
        {"$ref": "#/$defs/Item"},
    ):
        schema = {
            "type": "object",
            "additionalProperties": annotated,
            "$defs": {"Item": {"type": "string", "x-semantic-type": "email_id"}},
        }
        with pytest.raises(SemanticContractError):
            resolve_local_schema(schema)


def test_native_set_clear_shapes_keep_their_required_and_forbidden_fields() -> None:
    parameter = ParameterSchema(
        "change",
        "object",
        True,
        "Set or clear",
        schema={
            "type": "object",
            "properties": {
                "action": {"enum": ["set", "clear"]},
                "address": {"type": "string", "x-semantic-type": "physical_address"},
            },
            "allOf": [
                {
                    "if": {"properties": {"action": {"const": "set"}}},
                    "then": {"required": ["address"]},
                    "else": {"not": {"required": ["address"]}},
                }
            ],
        },
    )
    leaves = manifest_semantics.parameter_semantic_leaves(
        parameter, {"action": "set"}, partial=True
    )
    assert len(leaves) == 1 and leaves[0].parameter.required
    assert (
        manifest_semantics.parameter_semantic_leaves(parameter, {"action": "clear"}, partial=True)
        == ()
    )


def test_a_condition_using_uninterpreted_bounds_is_explicitly_refused() -> None:
    with pytest.raises(SemanticContractError):
        resolve_local_schema({"if": {"type": "number", "minimum": 5}, "then": {"type": "integer"}})


@pytest.mark.parametrize(
    "predicate", [{"enum": "sms"}, {"type": "not-a-json-type"}, {"anyOf": {"type": "string"}}]
)
def test_malformed_predicate_cannot_silently_select_a_branch(predicate: dict[str, object]) -> None:
    with pytest.raises(SemanticContractError):
        resolve_local_schema({"if": predicate, "then": {"type": "string"}})


def test_a_conditional_non_null_constraint_removes_nullable_prerequisite_ambiguity() -> None:
    parameter = ParameterSchema(
        "change",
        "object",
        True,
        "Set or clear",
        schema={
            "type": "object",
            "properties": {
                "action": {"enum": ["set", "clear"]},
                "address": {
                    "anyOf": [
                        {"type": "string", "x-semantic-type": "physical_address"},
                        {"type": "null"},
                    ]
                },
            },
            "if": {"properties": {"action": {"const": "set"}}},
            "then": {"required": ["address"], "properties": {"address": {"type": "string"}}},
            "else": {"not": {"required": ["address"]}},
        },
    )
    leaves = manifest_semantics.parameter_semantic_leaves(
        parameter, {"action": "set"}, partial=True
    )
    assert len(leaves) == 1 and leaves[0].parameter.required
