"""One native argument admission for direct Pipeline and ReAct coroutine calls.

ReAct refuses an option the tool never declared: its model reads the refusal and
corrects the call. A Pipeline plan has no such turn (ADR-346), so the executor
asks for invented options to be dropped and said, never for a wrong value to be
repaired: any other validation error still refuses the whole call.
"""

import re
from collections.abc import Mapping, Sequence
from typing import Final, get_args

import structlog
from langchain_core.tools import BaseTool
from pydantic import AliasChoices, AliasPath, BaseModel, ValidationError
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from src.domains.agents.registry.value_contracts import SemanticContractError
from src.domains.agents.semantic.schema_paths import SchemaBudget
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.infrastructure.mcp.gated_tool import EffectGatedMCPTool, parse_mcp_wire_arguments

logger = structlog.get_logger(__name__)

#: An invented option is logged by name only when it reads as one; any other key
#: (an address, a sentence) may be a person's data and is logged as its position.
_OPTION_NAME: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


def _supplied_field(
    source: dict[str, object], name: str, field: FieldInfo, model: BaseModel
) -> object:
    """Follow the validated model's declared input aliases, never serialization aliases."""
    config = type(model).model_config
    alias = field.validation_alias or field.alias or name
    choices = alias.choices if isinstance(alias, AliasChoices) else [alias]
    if config.get("validate_by_alias", True):
        for choice in choices:
            path = choice if isinstance(choice, AliasPath) else AliasPath(choice)
            value: object = path.search_dict_for_path(source)
            if value is not PydanticUndefined:
                return value
    if alias == name or config.get("validate_by_name", config.get("populate_by_name", False)):
        return source.get(name, PydanticUndefined)
    return PydanticUndefined


def _model_preserves_kinds(
    original: object, model: BaseModel, budget: SchemaBudget, depth: int
) -> bool:
    if not isinstance(original, dict):
        return True
    for name, field in type(model).model_fields.items():
        if name not in model.model_fields_set:
            continue
        before = _supplied_field(original, name, field, model)
        if before is not PydanticUndefined and not _preserves_kinds(
            before, getattr(model, name), budget, depth + 1
        ):
            return False
    return True


def _scalar_preserves_value(original: object, validated: object) -> bool:
    """Keep boolean kinds and numeric values exact across safe model normalization."""
    if isinstance(original, bool):
        return isinstance(validated, bool)
    if isinstance(original, int | float) and isinstance(validated, int | float):
        return original == validated
    return True


def _preserves_kinds(
    original: object, validated: object, budget: SchemaBudget, depth: int = 0
) -> bool:
    """Reject invented scalar values after Pydantic's own validation and normalization."""
    if original is validated:
        return True
    budget.visit(depth)
    if isinstance(validated, BaseModel):
        return _model_preserves_kinds(original, validated, budget, depth)
    if isinstance(original, dict):
        return isinstance(validated, dict) and all(
            key in validated and _preserves_kinds(value, validated[key], budget, depth + 1)
            for key, value in original.items()
        )
    if isinstance(original, list):
        return (
            isinstance(validated, list | tuple)
            and len(original) == len(validated)
            and all(
                _preserves_kinds(before, after, budget, depth + 1)
                for before, after in zip(original, validated, strict=True)
            )
        )
    return _scalar_preserves_value(original, validated)


def _provided_arguments(model: BaseModel) -> dict[str, object]:
    """Keep supplied validated values; Python owns omitted coroutine defaults."""
    return {
        name: getattr(model, name)
        for name in type(model).model_fields
        if name in model.model_fields_set
    }


def _declared_input_names(schema: object) -> set[str]:
    """Collect code/server-declared field names, never names taken from an input value."""
    pending = [schema]
    seen: set[type[BaseModel]] = set()
    names: set[str] = set()
    while pending:
        annotation = pending.pop()
        if not isinstance(annotation, type) or not issubclass(annotation, BaseModel):
            pending.extend(get_args(annotation))
            continue
        if annotation in seen:
            continue
        seen.add(annotation)
        for name, field in annotation.model_fields.items():
            names.add(name)
            alias = field.validation_alias or field.alias
            choices = alias.choices if isinstance(alias, AliasChoices) else [alias]
            for choice in choices:
                parts = choice.path if isinstance(choice, AliasPath) else [choice]
                names.update(part for part in parts if isinstance(part, str))
            pending.append(field.annotation)
    return names


def _validation_message(error: ValidationError, schema: object) -> str:
    """Keep declared paths useful while withholding dictionary keys and unknown arguments."""
    names = _declared_input_names(schema)
    issues = []
    for issue in error.errors(include_input=False, include_url=False):
        path = ".".join(
            part if isinstance(part, str) and part in names else "[item]" for part in issue["loc"]
        )
        issues.append(f"{path}: {issue['type']}")
    return "INVALID_INPUT: " + "; ".join(issues)


def _invented_positions(error: ValidationError) -> list[tuple[str | int, ...]]:
    """The positions refused ONLY for being undeclared; any other error keeps them all."""
    issues = error.errors(include_input=False, include_url=False)
    if not issues or any(issue["type"] != "extra_forbidden" for issue in issues):
        return []
    return [tuple(issue["loc"]) for issue in issues]


def _without_position(value: object, position: Sequence[str | int]) -> object:
    """Copy only the containers on the path; shared values, the runtime included, stay as is."""
    if not position:
        return value
    head, rest = position[0], position[1:]
    if isinstance(value, dict) and head in value:
        if not rest:
            return {key: child for key, child in value.items() if key != head}
        return {**value, head: _without_position(value[head], rest)}
    if isinstance(value, list) and isinstance(head, int) and 0 <= head < len(value):
        copied = list(value)
        copied[head] = _without_position(value[head], rest)
        return copied
    return value


def _spelled_position(position: Sequence[str | int]) -> str:
    """A logged position names declared-looking options, never an arbitrary key."""
    spelled = ""
    for part in position:
        if isinstance(part, int):
            spelled += f"[{part}]"
        elif _OPTION_NAME.fullmatch(part):
            spelled += f".{part}" if spelled else part
        else:
            spelled += "[item]"
    return spelled


def validated_schema_input(
    schema: type[BaseModel],
    arguments: Mapping[str, object],
    *,
    invented_by: str | None = None,
) -> dict[str, object] | UnifiedToolOutput:
    """Validate through the actual native model, preserving its safe normalization.

    The model owns aliases, bounds and formats. A comparison with its supplied
    values additionally refuses bool-to-number, container-to-text and lossy numeric
    conversions. No input value or custom validator exception text is published.

    Args:
        schema: The tool's complete native input model.
        arguments: The supplied arguments, runtime included.
        invented_by: The calling tool's name when options it never declared are to be
            dropped and logged rather than refused (the Pipeline); ``None`` refuses them.

    Returns:
        The validated supplied arguments, or a typed ``INVALID_INPUT`` refusal.
    """
    try:
        model = schema.model_validate(dict(arguments), extra="forbid")
        if not _preserves_kinds(dict(arguments), model, SchemaBudget()):
            return UnifiedToolOutput.failure(
                message="INVALID_INPUT: Argument conversion would change a value's declared kind.",
                error_code=ToolErrorCode.INVALID_INPUT,
            )
        return _provided_arguments(model)
    except ValidationError as error:
        invented = _invented_positions(error) if invented_by is not None else []
        if not invented:
            return UnifiedToolOutput.failure(
                message=_validation_message(error, schema),
                error_code=ToolErrorCode.INVALID_INPUT,
            )
        # A mechanical repair of the model's call (a parameter the tool never declared is
        # left out, the rest admitted strictly): logged, never reported as a defect.
        logger.info(
            "tool_hallucinated_params_stripped",
            tool_name=invented_by,
            stripped_params=sorted(_spelled_position(position) for position in invented),
        )
        kept: object = dict(arguments)
        for position in invented:
            kept = _without_position(kept, position)
        # A second, strict pass: what remains is admitted exactly as a direct call.
        return validated_schema_input(schema, _mapping(kept))
    except SemanticContractError:
        return UnifiedToolOutput.failure(
            message="INVALID_INPUT: Argument structure exceeds the supported depth or size.",
            error_code=ToolErrorCode.INVALID_INPUT,
        )


def _mapping(value: object) -> dict[str, object]:
    """Pruning a dictionary keeps a dictionary; anything else is no argument mapping."""
    return value if isinstance(value, dict) else {}


def validated_tool_input(
    tool: BaseTool,
    arguments: Mapping[str, object],
    *,
    drop_invented: bool = False,
) -> dict[str, object] | UnifiedToolOutput:
    """Admit native input through its model; retain the MCP server's own wire policy.

    Args:
        tool: The resolved tool instance.
        arguments: The supplied arguments, runtime included.
        drop_invented: Drop and log options the native tool never declared (the
            Pipeline, which cannot re-plan); ReAct leaves it off so its model corrects.

    Returns:
        The admitted arguments, or a typed ``INVALID_INPUT`` refusal.
    """
    if not isinstance(tool, EffectGatedMCPTool):
        return validated_schema_input(
            tool.get_input_schema(), arguments, invented_by=tool.name if drop_invented else None
        )
    try:
        return parse_mcp_wire_arguments(tool.args_schema, dict(arguments))
    except ValidationError as error:
        return UnifiedToolOutput.failure(
            message=_validation_message(error, tool.args_schema),
            error_code=ToolErrorCode.INVALID_INPUT,
        )
