"""Adversarial schema witnesses: coverage is per path and per alternative."""

import copy

import pytest

from src.domains.agents.registry.semantic_schema_inventory import schema_fields

pytestmark = pytest.mark.unit


def test_typing_container_does_not_cover_new_sibling_or_array_child() -> None:
    fields = schema_fields(
        {
            "type": "object",
            "x-semantic-type": "Person",
            "properties": {
                "name": {"type": "string", "x-semantic-type": "Text"},
                "aliases": {"type": "array", "items": {"type": "string"}},
            },
        },
        path="person",
    )
    untyped = {field.path for field in fields if not field.classified}
    assert untyped == {"person.aliases", "person.aliases[]"}


def test_shared_local_reference_is_walked_at_each_path_and_in_every_union() -> None:
    fields = schema_fields(
        {
            "$defs": {"a/b": {"type": "object", "properties": {"id": {"type": "string"}}}},
            "type": "object",
            "properties": {
                "left": {"$ref": "#/$defs/a~1b"},
                "right": {"anyOf": [{"$ref": "#/$defs/a~1b"}, {"type": "null"}]},
            },
        }
    )
    assert {field.path for field in fields} >= {"left.id", "right.id"}
    assert any(field.branch for field in fields if field.path == "right.id")


@pytest.mark.parametrize(
    "keyword,value",
    [
        ("default", "new"),
        ("maxLength", 20),
        ("enum", ["x", "y"]),
        ("x-semantic-role", {"role": "identity"}),
    ],
)
def test_behavior_changes_invalidate_existing_field_fingerprint(
    keyword: str, value: object
) -> None:
    original: dict[str, object] = {"type": "string"}
    changed = {**original, keyword: value}
    assert (
        schema_fields(original, path="q")[0].fingerprint
        != schema_fields(changed, path="q")[0].fingerprint
    )


def test_documentation_and_branch_order_do_not_change_fingerprints() -> None:
    original: dict[str, object] = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    changed = {
        "description": "New documentation",
        "examples": ["value"],
        "anyOf": [{"type": "integer"}, {"type": "string", "title": "Label"}],
    }
    assert {(f.branch, f.fingerprint) for f in schema_fields(original, path="q")} == {
        (f.branch, f.fingerprint) for f in schema_fields(changed, path="q")
    }


def test_required_change_invalidates_child_but_new_sibling_keeps_existing_child() -> None:
    original: dict[str, object] = {
        "type": "object",
        "properties": {"name": {"type": "string"}},
    }
    sibling = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
    }
    required = {**original, "required": ["name"]}
    first = next(f for f in schema_fields(original) if f.path == "name")
    assert (
        first.fingerprint == next(f for f in schema_fields(sibling) if f.path == "name").fingerprint
    )
    assert (
        first.fingerprint
        != next(f for f in schema_fields(required) if f.path == "name").fingerprint
    )


def test_data_inside_default_is_not_stripped_as_documentation() -> None:
    schema: dict[str, object] = {"type": "object", "default": {"description": "a"}}
    other = copy.deepcopy(schema)
    other["default"] = {"description": "b"}
    assert (
        schema_fields(schema, path="q")[0].fingerprint
        != schema_fields(other, path="q")[0].fingerprint
    )


@pytest.mark.parametrize(
    "schema",
    [
        {"$ref": "https://invalid.test/schema"},
        {"$ref": "#/$defs/missing"},
        {"$defs": {"A": {"$ref": "#/$defs/A"}}, "$ref": "#/$defs/A"},
    ],
)
def test_unresolvable_schema_never_counts_as_covered(schema: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        schema_fields(schema, path="q")


def test_disposition_requires_closed_category_and_a_reason() -> None:
    with pytest.raises(ValueError):
        schema_fields(
            {
                "type": "string",
                "x-semantic-disposition": {"category": "control", "reason": " "},
            },
            path="q",
        )
    with pytest.raises(ValueError):
        schema_fields(
            {
                "type": "string",
                "x-semantic-disposition": {"category": "whatever", "reason": "Because"},
            },
            path="q",
        )
    fields = schema_fields(
        {
            "type": "string",
            "x-semantic-disposition": {
                "category": "control",
                "reason": "Pagination cursor",
            },
        },
        path="q",
    )
    assert fields[0].classified


def test_nullable_alternative_and_closed_object_are_contract_constraints() -> None:
    nullable = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    nonnull = {"anyOf": [{"type": "integer"}]}
    assert schema_fields(nullable, path="offset") != schema_fields(nonnull, path="offset")
    closed = {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "additionalProperties": False,
    }
    opened = {"type": "object", "properties": {"id": {"type": "string"}}}
    assert schema_fields(closed) != schema_fields(opened)


def test_conditional_required_rule_constrains_properties_declared_outside_branch() -> None:
    schema = {
        "type": "object",
        "properties": {"patch": {"type": "string"}},
        "allOf": [
            {
                "if": {"properties": {"kind": {"const": "write"}}},
                "then": {"required": ["patch"]},
            }
        ],
    }
    simple = {"type": "object", "properties": {"patch": {"type": "string"}}}
    field = next(f for f in schema_fields(schema) if f.path == "patch" and not f.branch)
    assert field.fingerprint != schema_fields(simple)[0].fingerprint


def test_reference_sibling_annotation_classifies_same_value_without_covering_children() -> None:
    schema = {
        "$defs": {"Id": {"type": "string"}},
        "$ref": "#/$defs/Id",
        "x-semantic-type": "email_id",
    }
    assert all(field.classified for field in schema_fields(schema, path="id"))


def test_null_annotation_is_validated_and_remains_visible_to_unknown_type_audit() -> None:
    fields = schema_fields({"type": "null", "x-semantic-type": "UnknownType"}, path="q")
    assert fields[0].semantic_type == "UnknownType"
    assert schema_fields({"type": "null"}, path="q")[0].classified


def test_adding_object_sibling_inside_union_keeps_existing_branch_identity_and_debt() -> None:
    base = {
        "anyOf": [
            {"type": "object", "properties": {"id": {"type": "string"}}},
            {"type": "null"},
        ]
    }
    changed = {
        "anyOf": [
            {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "new_name": {"type": "string"},
                },
            },
            {"type": "null"},
        ]
    }
    old = next(f for f in schema_fields(base, path="result") if f.path == "result.id")
    new = next(f for f in schema_fields(changed, path="result") if f.path == "result.id")
    assert old.branch == new.branch
    assert old.fingerprint == new.fingerprint


def test_reference_expansion_is_bounded_even_without_named_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.agents.registry import semantic_schema_inventory

    definitions: dict[str, object] = {"node0": {}}
    for index in range(1, 11):
        reference = {"$ref": f"#/$defs/node{index - 1}"}
        definitions[f"node{index}"] = {"allOf": [reference, reference]}
    monkeypatch.setattr(semantic_schema_inventory, "_MAX_FIELDS", 1000)
    with pytest.raises(ValueError, match="limit"):
        schema_fields({"$defs": definitions, "$ref": "#/$defs/node10"})


def test_literal_dotted_property_does_not_collide_with_nested_path() -> None:
    fields = schema_fields(
        {
            "type": "object",
            "properties": {
                "a.b": {"type": "string"},
                "a": {"type": "object", "properties": {"b": {"type": "string"}}},
            },
        }
    )
    assert len({field.path for field in fields}) == 3


@pytest.mark.parametrize(
    "branch",
    [
        {"type": "string", "enum": ["a", "b"]},
        {"type": ["string", "null"]},
        {"type": "object", "properties": {"kind": {"enum": ["a", "b"]}, "id": {"type": "string"}}},
    ],
)
def test_unordered_branch_vocabulary_has_stable_identity(branch: dict[str, object]) -> None:
    changed = copy.deepcopy(branch)
    if "enum" in changed:
        changed["enum"] = ["b", "a"]
    elif "properties" in changed:
        changed["properties"] = {"kind": {"enum": ["b", "a"]}, "id": {"type": "string"}}
    else:
        changed["type"] = ["null", "string"]
    first = schema_fields({"anyOf": [branch]}, path="value")
    second = schema_fields({"anyOf": [changed]}, path="value")
    assert {(f.path, f.branch, f.fingerprint) for f in first} == {
        (f.path, f.branch, f.fingerprint) for f in second
    }


def test_conflicting_reference_annotation_is_not_erased() -> None:
    with pytest.raises(ValueError, match="Conflicting"):
        schema_fields(
            {
                "$defs": {"Id": {"type": "string", "x-semantic-type": "UnknownTarget"}},
                "$ref": "#/$defs/Id",
                "x-semantic-type": "email_id",
            },
            path="id",
        )


@pytest.mark.parametrize("keyword", ["anyOf", "oneOf", "allOf"])
def test_conflicting_branch_annotation_is_refused_never_overwritten(keyword: str) -> None:
    """A branch describes the same value: a second meaning confirms, never replaces."""
    with pytest.raises(ValueError, match="Conflicting"):
        schema_fields(
            {
                "x-semantic-type": "email_address",
                keyword: [{"type": "string", "x-semantic-type": "phone_number"}],
            },
            path="value",
        )
    confirmed = schema_fields(
        {
            "x-semantic-type": "email_address",
            keyword: [{"type": "string", "x-semantic-type": "email_address"}],
        },
        path="value",
    )
    assert all(field.semantic_type == "email_address" for field in confirmed)


@pytest.mark.parametrize(
    "rule",
    [
        {"allOf": [{"$ref": "#/$defs/Rule"}]},
        {"if": {"properties": {"kind": {"const": "write"}}}, "then": {"$ref": "#/$defs/Rule"}},
        {"dependentSchemas": {"kind": {"$ref": "#/$defs/Rule"}}},
    ],
)
def test_referenced_presence_rule_changes_affected_field_contract(rule: dict[str, object]) -> None:
    before = {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "$defs": {"Rule": {"required": []}},
        **rule,
    }
    after = {**before, "$defs": {"Rule": {"required": ["id"]}}}
    old = next(f for f in schema_fields(before) if f.path == "id" and not f.branch)
    new = next(f for f in schema_fields(after) if f.path == "id" and not f.branch)
    assert old.fingerprint != new.fingerprint
