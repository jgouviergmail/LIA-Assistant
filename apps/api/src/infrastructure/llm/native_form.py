"""Which native request a structured-output schema is asked in, decided once (ADR-306).

The door asks a provider in one of two kinds of request. A ``json_schema`` request is COMPILED
into a grammar by the provider — Claude's native JSON for an admitted schema, OpenAI's strict mode
for a strict-compatible one, Ollama's ``format`` always —; a ``function_calling`` request DECLARES
a function to a permissive decoder. The first carries the class, sent fixed-shape; the second the
schema as Pydantic publishes it (``output_schema.request_form``). ``allow_constrained`` is the
caller's: off, no form of the door's choosing compiles a grammar — the tolerant form a refused
shape is sent in once (``structured_output_forms``).

One native door cannot carry one kind of schema at all (:func:`native_door_carries`): Gemini's
function calling and a union of objects, asked there as prompt-engineered JSON.

Extracted from ``structured_output`` (complexity and file-size ratchets), which re-exports
:func:`native_structured_method` and :func:`resolve_strict_mode`.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final

from pydantic import BaseModel, TypeAdapter

from src.core.constants import CAPABILITY_PROVENANCE_VERIFIED
from src.infrastructure.llm.anthropic_schema import uses_native_json_schema
from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache
from src.infrastructure.llm.model_profiles import ModelProfile
from src.infrastructure.llm.output_schema import request_form
from src.infrastructure.llm.strict_schema import _analyze_schema_strict_compatibility

#: The providers whose function calling cannot carry a union of objects. Measured 2026-11-25
#: (LS-2 proof) on Gemini, on both tagged unions of the census, sixteen calls of sixteen failing:
#: its adapter drops ``oneOf`` and ``const`` from a function declaration, so the model is told
#: nothing of the union and writes a string; sent as ``anyOf`` — tags as ``enum`` or not — the
#: call comes back MALFORMED_FUNCTION_CALL or with a tag the read refuses. The prompted JSON
#: answered four of four.
NO_OBJECT_UNION_IN_A_FUNCTION: Final = frozenset({"gemini"})
#: The keywords of a JSON schema whose value is a mapping of schemas, a list of them, or one.
_HOLDS_MAP: Final = ("properties", "$defs")
_HOLDS_LIST: Final = ("anyOf", "oneOf", "allOf", "prefixItems")
_HOLDS_ONE: Final = ("items", "additionalProperties")


def native_door_carries(provider: str, schema: type[BaseModel]) -> bool:
    """Whether the provider's native door can carry this schema at all.

    Args:
        provider: The resolved provider id.
        schema: The schema the door was given.

    Returns:
        False for a union of objects on a provider whose function calling cannot carry one:
        the request is then asked as prompt-engineered JSON, which declares no function.
    """
    return provider not in NO_OBJECT_UNION_IN_A_FUNCTION or not _holds_object_union(schema)


@lru_cache(maxsize=256)
def _holds_object_union(schema: type[BaseModel]) -> bool:
    """Whether the schema Pydantic publishes holds a union of two objects or more, anywhere."""
    root = TypeAdapter(schema).json_schema()
    definitions = root.get("$defs", {})
    stack: list[object] = [root]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        for key in ("oneOf", "anyOf"):
            branches = node.get(key)
            if isinstance(branches, list) and _objects_among(branches, definitions) > 1:
                return True
        for key in _HOLDS_MAP:
            held = node.get(key)
            if isinstance(held, dict):
                stack.extend(held.values())
        for key in _HOLDS_LIST:
            held = node.get(key)
            if isinstance(held, list):
                stack.extend(held)
        stack.extend(node.get(key) for key in _HOLDS_ONE)
    return False


def _objects_among(branches: list[object], definitions: dict[str, Any]) -> int:
    """How many branches of a union are objects, a reference read through its definition."""
    count = 0
    for branch in branches:
        if not isinstance(branch, dict):
            continue
        reference = branch.get("$ref")
        if isinstance(reference, str):
            branch = definitions.get(reference.rsplit("/", 1)[-1], {})
        count += int(branch.get("type") == "object" or "properties" in branch)
    return count


def native_structured_method(provider: str, use_strict_mode: bool) -> dict[str, Any]:
    """The ``with_structured_output`` kwargs a provider's native path uses.

    - OpenAI with a strict-compatible schema: ``json_schema`` + ``strict=True``
      (100 % conformance).
    - Ollama: ``json_schema`` -- the native ``format`` field, grammar-constrained
      on the server for every model (ADR-267); the forced-tool mechanism would
      need ``tool_choice``, which Ollama does not implement.
    - Everyone else: ``function_calling`` (universal, permissive).

    Args:
        provider: LIA provider id.
        use_strict_mode: The verdict of :func:`resolve_strict_mode`.

    Returns:
        Keyword arguments for ``llm.with_structured_output``.
    """
    if use_strict_mode:
        return {"method": "json_schema", "strict": True}
    if provider == "ollama":
        return {"method": "json_schema"}
    return {"method": "function_calling"}


def resolve_strict_mode(
    is_strict_compatible: bool,
    provider: str,
    caps: ModelProfile | None,
) -> bool:
    """Decide whether to ask OpenAI for strict structured output.

    Three conditions, in order of authority. The schema must be compatible and
    the provider must be OpenAI -- strict mode is an OpenAI feature and no other
    provider accepts the flag. Then, and only then, the catalogue may *narrow*
    the answer.

    It may narrow it only when a HUMAN filled the column -- provenance
    ``verified`` and nothing else. This is narrower than the context-window
    rule, and deliberately so: **``capability_provenance`` is row-level but the
    evidence behind it is field-level.** ``imported`` means the vendored
    registries corroborated the fields they publish
    (``sync_diff.CORRECTABLE_FIELDS``); ``supports_strict_mode`` is not among
    them and no public registry publishes it at all.

    Measured 2026-08-24, and this is the trap: after the ADR-244 correction, 41
    active OpenAI rows are ``imported`` while still carrying the unfilled
    ``supports_strict_mode=false`` -- ``gpt-4.1``, ``gpt-5.2``, ``gpt-5.4-mini``
    among them. Trusting ``imported`` here would switch all 41 off the strict
    path on the strength of a column default the import never touched. Only a
    human edit (``LLMModelService.update``, which stamps ``verified``) is
    evidence about this field.

    Args:
        is_strict_compatible: Whether the schema itself can be strict.
        provider: The resolved provider id.
        caps: The model's catalogue profile, or ``None`` when it is outside the
            catalogue -- in which case the heuristic is kept unchanged.

    Returns:
        Whether to pass ``strict=True``.
    """
    if not is_strict_compatible or provider != "openai":
        return False
    if caps is None or caps.capability_provenance != CAPABILITY_PROVENANCE_VERIFIED:
        return True
    return caps.supports_strict_mode


@dataclass(frozen=True)
class NativeForm:
    """The native request a schema is asked in, and what decided it.

    Attributes:
        anthropic_json: Claude's native JSON (an admitted schema, a declared generation).
        strict_compatible: The strict analysis' verdict on the schema.
        strict_reason: Why (for the logs and metrics).
        caps: The model's catalogue profile, when the catalogue knows it.
        use_strict_mode: OpenAI's strict mode is asked.
    """

    anthropic_json: bool
    strict_compatible: bool
    strict_reason: str
    caps: ModelProfile | None
    use_strict_mode: bool

    @property
    def constrained(self) -> bool:
        """A form of the door's choosing the provider compiles (Claude's JSON, strict mode)."""
        return self.anthropic_json or self.use_strict_mode

    @property
    def provenance(self) -> str | None:
        """Who filled the catalogue row that may narrow the strict mode."""
        return self.caps.capability_provenance if self.caps is not None else None

    def method_kwargs(self, provider: str) -> dict[str, Any]:
        """The ``with_structured_output`` kwargs of this form."""
        if self.anthropic_json:
            return {"method": "json_schema"}
        return native_structured_method(provider, self.use_strict_mode)

    def compiled(self, provider: str) -> bool:
        """Whether the provider compiles this request into a grammar."""
        return bool(self.method_kwargs(provider)["method"] == "json_schema")

    def answered_in_text(self, provider: str) -> bool:
        """Whether the answer is JSON text the door has to read itself.

        LangChain's own parser is made to show an unfinished answer: it closes what a cut one
        left open. OpenAI's strict mode is read by the vendor's SDK, to the end.
        """
        return self.compiled(provider) and not self.use_strict_mode

    def request(self, schema: type[BaseModel], provider: str) -> type[BaseModel] | dict[str, Any]:
        """What the request carries: the class to a grammar, the published schema otherwise."""
        return request_form(schema, compiled=self.compiled(provider))


def native_form(
    model_id: str, schema: type[BaseModel], provider: str, *, allow_constrained: bool
) -> NativeForm:
    """Decide the native request a schema is asked in.

    Args:
        model_id: The configured model id.
        schema: The schema the door was given.
        provider: The resolved provider id.
        allow_constrained: Whether a form the provider compiles may be chosen at all.

    Returns:
        The decided form.
    """
    strict_compatible, strict_reason = _analyze_schema_strict_compatibility(schema)
    caps = ModelCapabilitiesCache.get(model_id)
    return NativeForm(
        anthropic_json=(
            allow_constrained
            and provider == "anthropic"
            and uses_native_json_schema(model_id, schema)
        ),
        strict_compatible=strict_compatible,
        strict_reason=strict_reason,
        caps=caps,
        use_strict_mode=(
            allow_constrained and resolve_strict_mode(strict_compatible, provider, caps)
        ),
    )
