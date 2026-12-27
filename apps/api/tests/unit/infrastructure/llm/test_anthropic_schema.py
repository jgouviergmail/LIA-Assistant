"""Grammar admission preserves dynamic data and stays within the limits the vendor measured to."""

from __future__ import annotations

from typing import Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field, create_model

from scripts.llm.claude_grammar_ceiling import FAMILIES
from src.core.constants import (
    ANTHROPIC_GRAMMAR_MARGIN,
    ANTHROPIC_GRAMMAR_MEASURED_LIMIT,
    ANTHROPIC_GRAMMAR_WEIGHT_PROPERTY,
    ANTHROPIC_SCHEMA_MAX_UNIONS,
)
from src.domains.agents.services.analysis.query_analysis_schemas import QueryAnalysisOutput
from src.domains.agents.services.open_loop_extractor import OpenLoopExtraction
from src.domains.document_generation.schemas import SectionedContent, SlideContent
from src.infrastructure.llm.anthropic_schema import grammar_weight, uses_native_json_schema

pytestmark = pytest.mark.unit

#: What the admission admits: the measured limit less its margin.
CEILING = ANTHROPIC_GRAMMAR_MEASURED_LIMIT - ANTHROPIC_GRAMMAR_MARGIN

#: Where each family of ``scripts/llm/claude_grammar_ceiling.py`` stopped compiling on the
#: vendor's API (2026-11-25): its largest size that compiled, its smallest refused « The
#: compiled grammar is too large ». Each pair was asked twice and answered the same; the first
#: family was asked of a second model generation and answered the same.
MEASURED_BOUNDARIES: dict[str, tuple[int, int]] = {
    "strings": (73, 74),
    "integers": (73, 74),
    "booleans": (73, 74),
    "long_names": (73, 74),
    "dates": (73, 74),
    "enums_of_8": (73, 74),
    "arrays": (29, 30),
    "objects_of_3": (18, 19),
    "refs_of_3": (70, 71),
    "arrays_of_objects": (13, 14),
    "strings_with_8_unions": (57, 58),
    "strings_with_16_unions": (41, 42),
    "strings_with_1_array": (71, 72),
    "strings_with_8_nested_arrays": (41, 42),
    "strings_with_8_nullable_arrays": (45, 46),
    "strings_with_8_arrays_of_refs": (50, 51),
    "strings_with_8_nullable_refs": (54, 55),
    "strings_with_8_enum_refs": (65, 66),
    "strings_with_8_own_definitions": (53, 54),
    "strings_with_8_definitions_used_twice": (45, 46),
    "strings_with_8_two_scalar_unions": (57, 58),
    "strings_with_8_three_way_unions": (53, 54),
    "strings_with_8_object_unions": (50, 51),
}


class _Dynamic(BaseModel):
    values: dict[str, str]


class _UntypedItems(BaseModel):
    values: list[object]


class _Recursive(BaseModel):
    children: list[_Recursive] = Field(default_factory=list)


class _Tuple(BaseModel):
    coordinates: tuple[float, float]


class _Pattern(BaseModel):
    model_config = ConfigDict(regex_engine="python-re")
    value: str = Field(pattern=r"(?=prefix).*suffix")


class _Leaf(BaseModel):
    first: str
    second: str | None


def _wide(
    name: str, fields: int, annotation: object = int, default: object = ...
) -> type[BaseModel]:
    """A flat model of ``fields`` properties of one kind."""
    # Reserve the factory's named options explicitly: dynamically named fields
    # are field definitions, not possible configuration arguments, also in MyPy.
    return create_model(
        name,
        __config__=None,
        __doc__=None,
        __base__=BaseModel,
        __module__=__name__,
        __validators__=None,
        __cls_kwargs__=None,
        __qualname__=None,
        **{f"field_{index}": (annotation, default) for index in range(fields)},
    )


@pytest.mark.parametrize("schema", [_Dynamic, _UntypedItems, _Recursive, _Tuple, _Pattern])
def test_incompatible_schemas_keep_the_tool_path(schema: type[BaseModel]) -> None:
    """Never erase map keys or send grammar constructs the API cannot compile."""
    assert not uses_native_json_schema("claude-haiku-5-5", schema)


@pytest.mark.parametrize(
    "model",
    [
        "claude-haiku-5-5",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-opus-5-6",
        "claude-sonnet-5-6",
        "claude-sonnet-4-5",
    ],
)
def test_fixed_extraction_schema_is_eligible_without_changing_defaults(model: str) -> None:
    before = OpenLoopExtraction.model_json_schema()
    assert uses_native_json_schema(model, OpenLoopExtraction)
    assert OpenLoopExtraction.model_json_schema() == before
    assert OpenLoopExtraction().items == []


@pytest.mark.parametrize("model", ["claude-opus-6", "claude-3-5-sonnet", "claude-sonnet-4-0"])
def test_undeclared_and_legacy_generations_keep_the_tool_path(model: str) -> None:
    assert not uses_native_json_schema(model, OpenLoopExtraction)


# --------------------------------------------------------------- the measured size


@pytest.mark.parametrize("family", sorted(MEASURED_BOUNDARIES))
def test_the_weight_draws_every_boundary_the_vendor_drew(family: str) -> None:
    """Twenty-three families, one limit: what compiled weighs within it, what did not, more."""
    compiled, refused = MEASURED_BOUNDARIES[family]
    build = FAMILIES[family].build

    assert grammar_weight(build(compiled)) <= ANTHROPIC_GRAMMAR_MEASURED_LIMIT
    assert grammar_weight(build(refused)) > ANTHROPIC_GRAMMAR_MEASURED_LIMIT


def test_every_measured_family_is_held() -> None:
    """A family the bench searches for a boundary has its boundary written here."""
    assert set(FAMILIES) == set(MEASURED_BOUNDARIES)


def test_what_the_vendor_ignores_weighs_nothing() -> None:
    """Measured on a real schema: 2 048 more values of an enumeration, or no word at all."""

    class Worded(BaseModel):
        """A description."""

        value: Literal["one", "two", "three", "four", "five", "six"] = Field(
            description="Every word a schema says of a property."
        )

    class Bare(BaseModel):
        value: Literal["one"]

    assert grammar_weight(Worded.model_json_schema()) == grammar_weight(Bare.model_json_schema())


def test_a_definition_weighs_once_however_often_it_is_referenced() -> None:
    """Measured: seventy references to one definition compile; seventy copies of it never would."""

    class Once(BaseModel):
        first: _Leaf

    class Twice(BaseModel):
        first: _Leaf
        second: _Leaf

    difference = grammar_weight(Twice.model_json_schema()) - grammar_weight(
        Once.model_json_schema()
    )

    assert difference == ANTHROPIC_GRAMMAR_WEIGHT_PROPERTY


# ------------------------------------------------------------------ the admission


@pytest.mark.parametrize("extra", [0, 1])
def test_a_schema_is_admitted_up_to_the_measured_limit_less_its_margin(extra: int) -> None:
    fields = CEILING // ANTHROPIC_GRAMMAR_WEIGHT_PROPERTY + extra

    assert uses_native_json_schema("claude-haiku-5-5", _wide("Wide", fields)) is (extra == 0)


def test_a_schema_inside_the_margin_keeps_the_tool_path() -> None:
    """It was measured to compile, one property short of the limit: the margin is what is kept."""
    fields = ANTHROPIC_GRAMMAR_MEASURED_LIMIT // ANTHROPIC_GRAMMAR_WEIGHT_PROPERTY
    schema = _wide("AtTheLimit", fields)

    assert grammar_weight(schema.model_json_schema()) <= ANTHROPIC_GRAMMAR_MEASURED_LIMIT
    assert not uses_native_json_schema("claude-haiku-5-5", schema)


def test_an_optional_property_keeps_the_tool_path() -> None:
    """Measured: sixteen optional strings alone are « too complex », under the published 24."""
    assert not uses_native_json_schema("claude-haiku-5-5", _wide("OneOptional", 1, str, ""))


@pytest.mark.parametrize("extra", [0, 1])
def test_the_published_ceiling_on_unions_holds(extra: int) -> None:
    schema = _wide("UnionFields", ANTHROPIC_SCHEMA_MAX_UNIONS + extra, str | None)

    assert uses_native_json_schema("claude-haiku-5-5", schema) is (extra == 0)


def test_the_published_ceiling_counts_a_definition_once() -> None:
    """Measured: nine references to a definition of two unions compile, eighteen in all."""
    references = ANTHROPIC_SCHEMA_MAX_UNIONS + 2

    assert uses_native_json_schema("claude-haiku-5-5", _wide("ManyLeaves", references, _Leaf))


def test_the_measured_grammars_keep_their_verdicts() -> None:
    # Every census schema SENT to Claude (LS-2 proof, 2026-11-25): « The compiled grammar is too
    # large » for the query analysis and the slides, while the sectioned document — the largest
    # below them — compiled, and still did with three more properties.
    assert not uses_native_json_schema("claude-haiku-5-5", QueryAnalysisOutput)
    assert not uses_native_json_schema("claude-haiku-5-5", SlideContent)
    assert uses_native_json_schema("claude-haiku-5-5", SectionedContent)


def test_reused_definitions_are_not_mistaken_for_recursion() -> None:
    class Repeated(BaseModel):
        first: _Leaf
        second: _Leaf

    assert uses_native_json_schema("claude-haiku-5-5", Repeated)
