"""Published nested contracts retain their admission meaning across compositions."""

import pytest

from src.domains.agents.registry.schema_admission import admission_errors

pytestmark = pytest.mark.unit


def test_nested_reference_bounds_are_compared_at_the_referenced_leaf() -> None:
    published = {
        "type": "object",
        "properties": {"size": {"$ref": "#/$defs/Size"}},
        "$defs": {"Size": {"type": "integer", "maximum": 10}},
    }
    accepted = {
        "type": "object",
        "properties": {"size": {"$ref": "#/$defs/Other"}},
        "$defs": {"Other": {"type": "integer", "maximum": 3}},
    }
    assert admission_errors(published, accepted) == ("size:maximum",)


def test_nullable_union_reordering_and_documentation_are_not_mismatches() -> None:
    array = {"type": "array", "items": {"enum": ["a", "b"]}, "minItems": 1}
    offered = {"anyOf": [array, {"type": "null"}], "description": "Old wording"}
    accepted = {"anyOf": [{"type": "null"}, array], "description": "New wording"}
    assert admission_errors(offered, accepted) == ()


def test_an_unaccepted_nullable_branch_is_reported() -> None:
    offered = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    assert admission_errors(offered, {"type": "integer"}) == (":type",)


def test_oneof_is_not_anyof_when_two_branches_accept_the_same_value() -> None:
    offered = {"type": "integer"}
    accepted = {"oneOf": [{"type": "integer"}, {"type": "number"}]}
    assert admission_errors(offered, accepted), "A value matching twice is rejected by oneOf"


def test_disjoint_oneof_still_accepts_its_published_branch() -> None:
    offered = {"type": "integer"}
    accepted = {"oneOf": [{"type": "integer"}, {"type": "string"}]}
    assert admission_errors(offered, accepted) == ()


@pytest.mark.parametrize("required", [True, False])
def test_object_union_disjointness_requires_a_real_discriminator(required: bool) -> None:
    first = {
        "type": "object",
        "properties": {"mode": {"const": "first"}},
        "required": ["mode"] if required else [],
    }
    second = {
        "type": "object",
        "properties": {"mode": {"const": "second"}},
        "required": ["mode"] if required else [],
    }
    assert (not admission_errors(first, {"oneOf": [first, second]})) is required


def test_conjunctive_bounds_can_prove_a_tighter_published_contract() -> None:
    offered = {"allOf": [{"type": "integer", "minimum": 1}, {"minimum": 3}]}
    assert admission_errors(offered, {"type": "integer", "minimum": 2}) == ()


def test_open_object_cannot_promise_values_a_closed_model_refuses() -> None:
    field = {"type": "string"}
    offered = {"type": "object", "properties": {"id": field}}
    accepted = {**offered, "additionalProperties": False}
    assert admission_errors(offered, accepted) == (":additionalProperties",)


def test_required_nested_property_remains_required() -> None:
    offered = {"type": "object", "properties": {"id": {"type": "string"}}}
    assert admission_errors(offered, {**offered, "required": ["id"]}) == (".id:required",)


def test_documentation_named_default_data_is_never_erased() -> None:
    offered = {"type": "object", "default": {"description": "one"}}
    accepted = {"type": "object", "default": {"description": "two"}}
    assert admission_errors(offered, accepted) == (":default",)


def test_array_tuple_positions_are_not_reordered() -> None:
    offered = {"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer"}]}
    accepted = {"type": "array", "prefixItems": [{"type": "integer"}, {"type": "string"}]}
    assert admission_errors(offered, accepted) == (":prefixItems",)


@pytest.mark.parametrize(
    ("offered", "accepted", "compatible"),
    [
        (True, False, False),
        (False, True, True),
        (True, {"type": "integer"}, False),
        ({"type": "integer"}, True, True),
        (
            {"type": "object"},
            {"type": "object", "additionalProperties": {"type": "integer"}},
            False,
        ),
        (
            {"type": "object", "additionalProperties": {"type": "integer"}},
            {"type": "object", "additionalProperties": {"type": "number"}},
            True,
        ),
        ({"type": "object"}, {"type": "object", "properties": {"id": {"type": "integer"}}}, False),
        (
            {"type": "object", "additionalProperties": False},
            {"type": "object", "properties": {"id": {"type": "integer"}}},
            True,
        ),
    ],
)
def test_boolean_and_dynamic_object_contracts_are_not_silently_opened(
    offered: object, accepted: object, compatible: bool
) -> None:
    assert (not admission_errors(offered, accepted)) is compatible


@pytest.mark.parametrize(
    ("published", "accepted", "keyword"),
    [
        (
            {
                "type": "object",
                "properties": {"a": {}, "b": {"type": "string"}},
                "unevaluatedProperties": False,
            },
            {"type": "object", "properties": {"a": {}}, "unevaluatedProperties": False},
            "unevaluatedProperties",
        ),
        (
            {"type": "array", "prefixItems": [{"type": "string"}], "unevaluatedItems": False},
            {"type": "array", "unevaluatedItems": False},
            "unevaluatedItems",
        ),
    ],
)
def test_unevaluated_constraints_require_their_evaluation_context(
    published: dict[str, object], accepted: dict[str, object], keyword: str
) -> None:
    # {"b": "value"} / ["value"] pass publication but fail the target: the
    # target never evaluates the new property / tuple position.
    assert any(keyword in error for error in admission_errors(published, accepted))
    assert admission_errors(accepted, accepted) == ()


@pytest.mark.parametrize("keyword", ["items", "not", "prefixItems"])
def test_equal_reference_spellings_do_not_mean_equal_referenced_contracts(keyword: str) -> None:
    reference: object = {"$ref": "#/$defs/Value"}
    if keyword == "prefixItems":
        reference = [reference]
    nested = {keyword: reference}
    published = {"properties": {"result": nested}, "$defs": {"Value": {"type": "string"}}}
    accepted = {"properties": {"result": nested}, "$defs": {"Value": {"type": "integer"}}}
    assert admission_errors(published, accepted)
    assert admission_errors(published, published) == ()


def test_prefix_items_cannot_escape_the_targets_homogeneous_item_constraint() -> None:
    published = {"type": "array", "prefixItems": [{"type": "string"}], "items": {"type": "integer"}}
    accepted = {"type": "array", "items": {"type": "integer"}}
    assert admission_errors(published, accepted), "['value', 1] is not admitted by the target"


def test_conjunction_cannot_move_a_contains_bound_into_another_evaluation_scope() -> None:
    published = {"type": "array", "allOf": [{"contains": {"type": "integer"}}, {"maxContains": 0}]}
    accepted = {"type": "array", "contains": {"type": "integer"}, "maxContains": 0}
    assert admission_errors(published, accepted), "The isolated maxContains does not constrain [1]"


@pytest.mark.parametrize("composition", ["allOf", "anyOf", "oneOf"])
def test_target_compositions_keep_additional_properties_in_their_original_scope(
    composition: str,
) -> None:
    published = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "additionalProperties": False,
    }
    accepted = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        composition: [{"additionalProperties": False}],
    }
    assert admission_errors(
        published, accepted
    ), "The branch rejects {'a': 'value'} despite the sibling property declaration"


@pytest.mark.parametrize("composition", [None, "allOf", "anyOf", "oneOf"])
def test_contains_retains_its_implicit_minimum_in_each_evaluation_scope(
    composition: str | None,
) -> None:
    published: dict[str, object] = {
        "type": "array",
        "contains": {"type": "string"},
        "minContains": 0,
    }
    accepted: dict[str, object] = {"type": "array", "contains": {"type": "string"}}
    if composition is not None:
        accepted[composition] = [{"minContains": 0}]
    # [] satisfies publication, but the target's contains still requires one match.
    assert admission_errors(published, accepted)


@pytest.mark.parametrize(
    "target_fields",
    [{"additionalProperties": False}, {"properties": {"a": {"type": "integer"}}}],
)
def test_dynamic_source_properties_cannot_disappear_when_target_closes_or_types_them(
    target_fields: dict[str, object],
) -> None:
    source = {
        "type": "object",
        "patternProperties": {"^a$": {"type": "string"}},
        "additionalProperties": False,
    }
    # {"a": "value"} is admitted by the pattern, independently of additionalProperties.
    assert admission_errors(source, {"type": "object", **target_fields})
    assert admission_errors(source, {"type": "object"}) == ()
