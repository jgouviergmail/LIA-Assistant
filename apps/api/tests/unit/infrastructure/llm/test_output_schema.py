"""An output schema is SENT fixed-shape and READ leniently (ADR-306 amendment 2026-11-24).

A provider that compiles the schema into a grammar refuses it past an internal size, and each
optional property roughly doubles a part of that grammar: the schema a model receives lists every
property as required and admits no other key. What comes back is read the way it always was —
a key the model left out takes its Python default, a key it added is ignored — so a provider that
enforces no grammar loses nothing.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

import pytest
from langchain_anthropic.chat_models import convert_to_anthropic_tool
from langchain_core.utils.function_calling import convert_to_json_schema, convert_to_openai_tool
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from src.core.config import settings
from src.infrastructure.llm.anthropic_schema import uses_native_json_schema
from src.infrastructure.llm.output_schema import OutputSchema, request_form, require_fixed_shape
from src.infrastructure.llm.strict_schema import _analyze_schema_strict_compatibility

pytestmark = pytest.mark.unit


class _Line(OutputSchema):
    label: str = Field(default="", description="A label.")
    weight: int = 0


class _Answer(OutputSchema):
    nature: str = Field(description="What it is.")
    summary: str = Field(default="", description="A summary.")
    needs: list[str] = Field(default_factory=list)
    line: _Line = Field(default_factory=_Line)
    lines: list[_Line] = Field(default_factory=list)
    maybe: str | None = None


class _Legacy(BaseModel):
    nature: str = "information"
    summary: str = ""


def _objects(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """Every object of a JSON schema that names properties, $defs and nesting included."""
    found: list[dict[str, Any]] = []
    stack: list[Any] = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if isinstance(node.get("properties"), dict):
                found.append(node)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


def test_every_property_of_every_object_is_required_and_no_other_key_is_admitted() -> None:
    schema = _Answer.model_json_schema()
    objects = _objects(schema)
    assert len(objects) == 2  # the answer, and its line once in $defs
    for node in objects:
        assert node["required"] == list(node["properties"])
        assert node["additionalProperties"] is False
        # A default says « optional » to a reader of the schema; none is sent.
        assert all("default" not in prop for prop in node["properties"].values())


def test_a_model_s_omission_reads_as_the_default_and_an_extra_key_is_ignored() -> None:
    read = _Answer.model_validate({"nature": "action", "unasked": 1})
    assert read.summary == "" and read.needs == [] and read.maybe is None
    assert read.line == _Line() and read.lines == []
    nested = _Answer.model_validate({"nature": "x", "lines": [{"label": "a"}]})
    assert nested.lines == [_Line(label="a")]


@pytest.mark.parametrize(
    "sent",
    [
        lambda schema: convert_to_openai_tool(schema)["function"]["parameters"],
        lambda schema: convert_to_openai_tool(schema, strict=True)["function"]["parameters"],
        lambda schema: convert_to_json_schema(schema),
        lambda schema: convert_to_anthropic_tool(schema)["input_schema"],
    ],
    ids=["openai_tool", "openai_strict", "json_schema", "anthropic_tool"],
)
def test_every_provider_adapter_sends_the_fixed_shape(sent: Any) -> None:
    for node in _objects(sent(_Answer)):
        assert node["required"] == list(node["properties"])
        assert node["additionalProperties"] is False


def test_a_fixed_shape_is_what_a_strict_or_grammar_path_admits() -> None:
    assert _analyze_schema_strict_compatibility(_Answer) == (True, "compatible")
    assert _analyze_schema_strict_compatibility(_Legacy)[0] is False
    # Nothing optional is left to count against a grammar's ceiling.
    assert uses_native_json_schema("claude-haiku-5-5", _Answer) is True


def test_a_property_of_open_keys_keeps_its_own_shape() -> None:
    class _Open(OutputSchema):
        values: dict[str, str] = Field(default_factory=dict)

    schema = _Open.model_json_schema()
    assert schema["required"] == ["values"] and schema["additionalProperties"] is False
    # The open map is the provider's business: a strict path refuses it, as before.
    assert schema["properties"]["values"]["additionalProperties"] == {"type": "string"}
    assert _analyze_schema_strict_compatibility(_Open)[0] is False


class _Shared(BaseModel):
    """A model an API publishes as well: it does not inherit the base."""

    every: str = "day"
    until: int | None = None


class _Proposal(OutputSchema):
    title: str = Field(description="A title.")
    recurrence: _Shared | None = None
    recurrences: list[_Shared] = Field(default_factory=list)


def test_a_nested_model_that_does_not_inherit_is_sent_fixed_shape_too() -> None:
    # LS-2: the shape is given at send time to the whole tree, so a nested model shared with an
    # API contract needs no base of its own (the core layer imports nothing of this one).
    objects = _objects(_Proposal.model_json_schema())
    assert len(objects) == 2  # the proposal, and the shared model once in $defs
    for node in objects:
        assert node["required"] == list(node["properties"])
        assert node["additionalProperties"] is False
        assert all("default" not in prop for prop in node["properties"].values())


def test_what_an_api_publishes_is_untouched() -> None:
    # The shared model's own schema, and the core schema OpenAPI reads, keep their defaults.
    shared = _Shared.model_json_schema()
    assert shared["properties"]["every"]["default"] == "day"
    assert "required" not in shared
    published = TypeAdapter(_Proposal).json_schema()
    assert "required" in published and published["required"] == ["title"]


def test_a_property_named_properties_is_a_property_not_a_schema() -> None:
    class _Odd(OutputSchema):
        properties: str = ""
        items: list[str] = Field(default_factory=list)

    schema = _Odd.model_json_schema()
    assert set(schema["properties"]) == {"properties", "items"}
    assert schema["required"] == ["properties", "items"]
    assert "required" not in schema["properties"]["properties"]


class _Ready(BaseModel):
    status: Literal["ready"] = "ready"
    summary: str = ""


class _Pending(BaseModel):
    status: Literal["pending"] = "pending"
    reason: str = ""


class _Tagged(OutputSchema):
    resolution: Annotated[_Ready | _Pending, Field(discriminator="status")]
    pair: tuple[int, int] | None = None
    mixed: tuple[int, str] = (0, "")


def _keywords(schema: dict[str, Any]) -> set[str]:
    """Every key of every mapping of a JSON schema, property names included."""
    found: set[str] = set()
    stack: list[Any] = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            found.update(node)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


def test_a_tagged_union_and_a_tuple_are_sent_in_the_forms_every_grammar_compiles() -> None:
    # Measured 2026-11-25 (LS-2 proof): OpenAI's strict mode answers « 'oneOf' is not
    # permitted » and « array schema missing items », Gemini « items: missing field »; Claude
    # documents neither ``oneOf`` nor ``prefixItems``. A tagged union's branches exclude one
    # another by their tag, so ``anyOf`` says the same; a tuple is an array of its items.
    schema = _Tagged.model_json_schema()
    assert not _keywords(schema) & {"oneOf", "discriminator", "prefixItems"}
    union = schema["properties"]["resolution"]
    assert {branch["$ref"] for branch in union["anyOf"]} == {
        "#/$defs/_Ready",
        "#/$defs/_Pending",
    }
    pair = schema["properties"]["pair"]["anyOf"][0]
    assert pair == {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2}
    mixed = schema["properties"]["mixed"]
    assert mixed["items"] == {"anyOf": [{"type": "integer"}, {"type": "string"}]}
    assert (mixed["minItems"], mixed["maxItems"]) == (2, 2)
    # Each provider's admission now takes the grammar's own path.
    assert _analyze_schema_strict_compatibility(_Tagged) == (True, "compatible")
    assert uses_native_json_schema("claude-haiku-5-5", _Tagged) is True


def test_the_read_keeps_the_tag_and_the_tuple_exact() -> None:
    read = _Tagged.model_validate({"resolution": {"status": "pending", "reason": "x"}})
    assert read.resolution == _Pending(reason="x")
    assert read.pair is None and read.mixed == (0, "")
    assert _Tagged.model_validate(
        {"resolution": {"status": "ready"}, "pair": [2, 3], "mixed": [1, "a"]}
    ).pair == (2, 3)
    for wrong in (
        {"resolution": {"status": "unknown"}},
        {"resolution": {"status": "ready"}, "pair": [1, 2, 3]},
        {"resolution": {"status": "ready"}, "mixed": ["a", 1]},
    ):
        with pytest.raises(ValidationError):
            _Tagged.model_validate(wrong)


def test_a_declared_function_carries_what_pydantic_publishes_its_tuples_as_items() -> None:
    # Measured 2026-11-25 (LS-2 proof): Gemini's function calling answered five census schemas
    # sent as Pydantic publishes them and returned MALFORMED_FUNCTION_CALL, nothing produced,
    # for the same five sent fixed-shape — and for the two tagged unions sent as ``anyOf``. A
    # function declared to a permissive decoder says what may be left out by its defaults.
    assert request_form(_Tagged, compiled=True) is _Tagged
    declared = request_form(_Tagged, compiled=False)
    assert isinstance(declared, dict)
    assert declared["title"] == "_Tagged"
    assert declared["required"] == ["resolution"]
    assert "additionalProperties" not in declared
    assert declared["properties"]["pair"]["default"] is None
    assert "oneOf" in declared["properties"]["resolution"]
    # A tuple was refused by a permissive validator too (Gemini: « items: missing field »).
    assert "prefixItems" not in _keywords(declared)
    assert declared["properties"]["pair"]["anyOf"][0]["items"] == {"type": "integer"}


def test_a_tagged_union_s_own_published_schema_is_untouched() -> None:
    published = TypeAdapter(_Tagged).json_schema()
    assert "oneOf" in published["properties"]["resolution"]
    assert "prefixItems" in published["properties"]["pair"]["anyOf"][0]


def test_the_door_refuses_a_schema_that_would_not_be_sent_fixed_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Outside production a schema the census could not see is a defect, said at once.
    monkeypatch.setattr(settings, "environment", "development", raising=False)
    with pytest.raises(TypeError, match="_Legacy"):
        require_fixed_shape(_Legacy)
    require_fixed_shape(_Answer)


def test_in_production_the_door_says_it_and_still_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "environment", "production", raising=False)
    require_fixed_shape(_Legacy)  # logged, not raised: the call runs in the schema's own shape
