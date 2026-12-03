"""Conjunctive contracts share one value, never an independent alternative."""

import pytest

from src.domains.agents.registry.semantic_schema_inventory import schema_fields

pytestmark = pytest.mark.unit


def _conjunction(rule: dict[str, object], *, referenced: bool) -> dict[str, object]:
    return {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "sibling": {"type": "string"},
            "nested": {"type": "object", "properties": {"id": {"type": "string"}}},
        },
        "allOf": [{"$ref": "#/$defs/Rule"} if referenced else rule],
        "$defs": {"Rule": rule},
    }


@pytest.mark.parametrize("referenced", [False, True])
def test_explicit_conjunct_classifies_only_the_same_value(referenced: bool) -> None:
    fields = schema_fields(
        _conjunction(
            {"properties": {"id": {"type": "string", "x-semantic-type": "email_id"}}},
            referenced=referenced,
        )
    )
    identities = [field for field in fields if field.path == "id"]
    assert len(identities) == 2
    assert all(field.semantic_type == "email_id" for field in identities)
    assert {field.path for field in fields if not field.classified} == {
        "sibling",
        "nested",
        "nested.id",
    }


@pytest.mark.parametrize("referenced", [False, True])
def test_every_conjunctive_bound_reaches_the_unclassified_value(referenced: bool) -> None:
    first = _conjunction(
        {"properties": {"id": {"type": "string", "minLength": 1, "maxLength": 20}}},
        referenced=referenced,
    )
    second = _conjunction(
        {"properties": {"id": {"type": "string", "minLength": 2, "maxLength": 20}}},
        referenced=referenced,
    )
    original = {field.path: field for field in schema_fields(first) if not field.branch}
    changed = {field.path: field for field in schema_fields(second) if not field.branch}
    assert original["id"].fingerprint != changed["id"].fingerprint
    assert original["sibling"].fingerprint == changed["sibling"].fingerprint
    assert original["nested.id"].fingerprint == changed["nested.id"].fingerprint


@pytest.mark.parametrize(
    "annotation,first,second",
    [
        ("x-semantic-type", "email_id", "phone_number"),
        ("x-semantic-role", {"role": "identity"}, {"role": "reference"}),
        (
            "x-semantic-disposition",
            {"category": "control", "reason": "Pagination"},
            {"category": "description", "reason": "Display"},
        ),
    ],
)
def test_conflicting_conjunctive_annotations_are_refused(
    annotation: str, first: object, second: object
) -> None:
    with pytest.raises(ValueError, match="Conflicting"):
        schema_fields(
            {
                "type": "string",
                annotation: first,
                "allOf": [{"type": "string", annotation: second}],
            },
            path="id",
        )


@pytest.mark.parametrize("branch", ["anyOf", "oneOf", "then", "not"])
def test_alternative_and_conditional_annotations_do_not_classify_the_parent(branch: str) -> None:
    typed = {"type": "string", "x-semantic-type": "email_id"}
    fields = schema_fields(
        {"type": "string", branch: [typed] if branch in {"anyOf", "oneOf"} else typed},
        path="id",
    )
    assert not next(field for field in fields if not field.branch).classified
    assert any(field.classified for field in fields if field.branch)


def test_independent_alternatives_under_conjunction_never_share_classification() -> None:
    fields = schema_fields(
        {
            "allOf": [
                {"anyOf": [{"type": "string", "minLength": 10, "x-semantic-type": "email_id"}, {}]},
                {"anyOf": [{"type": "string"}, {"type": "integer"}]},
            ]
        },
        path="id",
    )
    alternatives = [field for field in fields if field.contract.get("type") == "string"]
    assert len(alternatives) == 2
    assert sum(field.classified for field in alternatives) == 1


def test_nested_conjunctions_share_only_within_the_same_alternative() -> None:
    fields = schema_fields(
        {
            "anyOf": [
                {"type": "string", "allOf": [{"allOf": [{"x-semantic-type": "email_id"}]}]},
                {"type": "integer"},
            ]
        },
        path="id",
    )
    string = next(field for field in fields if field.contract.get("type") == "string")
    integer = next(field for field in fields if field.contract.get("type") == "integer")
    assert string.semantic_type == "email_id"
    assert not integer.classified
    assert not fields[0].classified


def test_conjunct_order_is_irrelevant_without_overwriting_distinct_bounds() -> None:
    members = [{"minLength": 1}, {"maxLength": 20}]
    first = schema_fields({"type": "string", "allOf": members}, path="id")
    reordered = schema_fields({"type": "string", "allOf": list(reversed(members))}, path="id")
    changed = schema_fields({"type": "string", "allOf": [{"minLength": 2}, members[1]]}, path="id")
    assert {(f.branch, f.fingerprint) for f in first} == {
        (f.branch, f.fingerprint) for f in reordered
    }
    assert first[0].fingerprint != changed[0].fingerprint
