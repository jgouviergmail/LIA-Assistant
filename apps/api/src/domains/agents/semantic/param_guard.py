"""Runtime semantic parameter guard — last-resort net for semantic contracts.

Tool manifests annotate parameters with ``semantic_type`` (physical_address,
email_address, ...). When semantic domain expansion failed upstream, a plan
(or a ReAct tool call) can still pass a *person name* where an address or an
email is expected — the downstream API then geocodes/sends to something
arbitrary, and the wrong result may even be cached.

This guard checks final tool arguments (post Jinja2 / $steps resolution)
against the person names resolved for the current turn (``turn_person_names``):
an argument that is exactly a resolved person name on a guarded parameter fails fast
with a recoverable error BEFORE the paid API call, in both execution modes
(pipeline parallel executor + ReAct execute-tools node).

Fail-open by design: no manifest, no semantic_type, no resolved names, or an
unexpected registry error → no blocking. An exact match against the turn's
resolved person names is a collision signal. A genuinely homonymous location
passes only when an explicitly selected canonical field proves its role,
identity, account and unchanged value.

The same walk over guarded values (:func:`guarded_values`) feeds the optional
value-kind judgment (``semantic/jev_value_kind.py``), which can only ADD a
refusal this deterministic rule cannot see (ADR-120 amendment 2026-10-11).
"""

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.runnables import RunnableConfig

from src.core.field_names import FIELD_GUARD_REQUEST, FIELD_RESOLVED_PERSON_NAMES
from src.domains.agents.analysis.query_intelligence_helpers import get_qi_attr, turn_references
from src.domains.agents.analysis.resolved_references import (
    ResolvedReferenceEntry,
    fold_value,
    person_name_values,
)
from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.semantic.argument_values import semantic_argument_values
from src.domains.agents.semantic.core_types import load_core_types
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.proof_state import SEMANTIC_PROOF_CLOCK_KEY
from src.domains.agents.semantic.semantic_type import TypeCategory
from src.domains.agents.semantic.type_registry import get_registry
from src.domains.agents.semantic.value_bindings import (
    SEMANTIC_REGISTRY_PROOFS_KEY,
    SEMANTIC_SELECTED_SOURCES_KEY,
    SEMANTIC_SOURCE_OBSERVATIONS_KEY,
    SEMANTIC_SOURCE_REVISION_KEY,
    SEMANTIC_SOURCE_VALID_AFTER_KEY,
    SEMANTIC_VALUE_BINDINGS_KEY,
    SemanticValueBinding,
    parse_source_observations,
    parse_value_bindings,
    value_binding_exempts_collision,
)
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

# Semantic types the guard protects, with the human-readable label used in
# the recoverable error message shown to the LLM.
GUARDED_SEMANTIC_TYPES: dict[str, str] = {
    "physical_address": "physical address",
    "email_address": "email address",
    "locality": "place or locality",
}

# The guard's verdicts on a CHAINED source (ADR-335 amendment 2026-12-06): the field
# does not mean what the parameter accepts, its reading cannot vouch for it, or it
# holds no value. Written by ``source_freshness``, read here and by the refusal counter.
VALUE_KIND_UNRELATED_SOURCE = "unrelated_source"
VALUE_KIND_UNPROVEN_SOURCE = "unproven_source"
VALUE_KIND_EMPTY_SOURCE = "empty_source"

# What a guarded value IS, as the value-kind judgment names it, with the words
# the recoverable error uses. The order is the order the judgment is offered.
VALUE_KIND_LABELS: dict[str, str] = {
    "person_name": "a person's name",
    "postal_address": "a postal address",
    "place": "a place",
    "link": "a web link",
    "email_address": "an email address",
    "phone_number": "a phone number",
    "datetime": "a date or a time",
    "other": "another kind of value",
}


@dataclass(frozen=True)
class SemanticParamViolation:
    """A value of a kind its address/email-typed tool parameter refuses.

    Attributes:
        tool_name: Name of the tool whose call was intercepted.
        param_name: Manifest parameter carrying the guarded semantic type.
        semantic_type: The guarded semantic type (e.g. "physical_address").
        value: The offending argument value.
        value_kind: What the value-kind judgment found the value to be; None
            when the deterministic rule refused a resolved person name;
            ``unrelated_source`` when a chained field is not one the ontology
            relates to what the parameter accepts; ``unproven_source`` when a
            related field's reading is stale, foreign or changed;
            ``empty_source`` when the chained field holds no value.
    """

    tool_name: str
    param_name: str
    semantic_type: str
    value: str
    value_kind: str | None = None

    def llm_message(self) -> str:
        """Build the recoverable error message guiding the LLM.

        Returns:
            English technical message (the model reformulates in the user's
            language) explaining what was expected and how to recover.
        """
        expected = GUARDED_SEMANTIC_TYPES.get(self.semantic_type, self.semantic_type)
        article = "an" if expected[:1] in ("a", "e", "i", "o", "u") else "a"
        received = f"Parameter '{self.param_name}' of {self.tool_name} expects {article} {expected}"
        if self.value_kind == VALUE_KIND_UNRELATED_SOURCE:
            return (
                f"{received}, but the chained field is not {article} {expected} of the entity "
                f"read. Chain a field of that entity holding {article} {expected}, or pass the "
                "value the request states."
            )
        if self.value_kind == VALUE_KIND_EMPTY_SOURCE:
            return (
                f"{received}, but the chained field holds no value: the entity read has no "
                f"{expected}. Say so, chain {article} {expected} another step read, or pass "
                "the value the request states."
            )
        if self.value_kind == VALUE_KIND_UNPROVEN_SOURCE:
            return (
                f"{received}, but its selected source does not provide a current, compatible "
                "observation for this account. Read or resolve that source again, then retry "
                "with its exact field."
            )
        if self.value_kind is None or self.value_kind == "person_name":
            return (
                f"{received}, but received '{self.value}', which is a person's "
                f"name. Fetch the person's actual {expected} first (e.g. from "
                f"contacts), then retry with that value."
            )
        kind = VALUE_KIND_LABELS.get(self.value_kind, VALUE_KIND_LABELS["other"])
        return (
            f"{received}, but received '{self.value}', which is {kind}. Pass the "
            f"{expected} the request names, or look it up first, then retry."
        )


def _normalize(text: str) -> str:
    """Normalize a value for exact-match comparison (whitespace + case)."""
    return fold_value(text)


def collect_resolved_person_names(
    references: Sequence[ResolvedReferenceEntry],
) -> frozenset[str]:
    """Normalized PERSON names among the turn's resolved references.

    Only what a producer declared a person's name (``person_name_values``): a
    date, a place or the address the memory resolver returns for a location
    query never is — reading every value as a name blocked a places search on
    the city the person asked about (2026-10-11, ADR-120 amendment).

    Args:
        references: The turn's typed references.

    Returns:
        Frozen set of normalized names; empty when there is nothing to guard.
    """
    return frozenset(fold_value(value) for value in person_name_values(references))


def turn_person_names(state: Mapping[str, Any]) -> frozenset[str]:
    """The person names the guard checks for the CURRENT turn.

    Sourced from the state's query_intelligence — the only conduit that
    survives a HITL interrupt/resume, and rewritten on every turn.

    Args:
        state: The graph state.

    Returns:
        Frozen set of normalized names.
    """
    return collect_resolved_person_names(turn_references(state))


def config_with_person_names(
    config: RunnableConfig,
    state: Mapping[str, Any],
) -> RunnableConfig:
    """Return a config whose configurable carries the turn's person names and request.

    Called by the nodes that launch plan execution (task orchestrator,
    initiative) so the parallel executor's guard can read the names from
    config. Sourced from STATE — the only conduit that survives a HITL
    interrupt/resume (config is rebuilt on resume, ContextVars are lost).

    Args:
        config: The node's RunnableConfig.
        state: LangGraph state holding the turn's query_intelligence.

    Returns:
        The same config when there is nothing to guard, otherwise a shallow
        copy with ``resolved_person_names`` and the turn's request (read by the
        value-kind judgment) added to configurable.
    """
    names = turn_person_names(state)
    request = turn_request(state)
    config = config_with_binding_evidence(config, state)
    if not names and not request:
        return config
    configurable = dict(config.get("configurable") or {})
    if names:
        configurable[FIELD_RESOLVED_PERSON_NAMES] = sorted(names)
    if request:
        configurable[FIELD_GUARD_REQUEST] = request
    return {**config, "configurable": configurable}


def turn_request(state: Mapping[str, Any]) -> str | None:
    """The person's words for the CURRENT turn, from its query_intelligence.

    Args:
        state: The graph state.

    Returns:
        The original query, or None when the turn has none.
    """
    query = get_qi_attr(dict(state), "original_query", default=None)
    return query if isinstance(query, str) and query.strip() else None


def request_from_config(config: RunnableConfig) -> str | None:
    """Read the turn's request back from a config enriched by config_with_person_names."""
    request = (config.get("configurable") or {}).get(FIELD_GUARD_REQUEST)
    return request if isinstance(request, str) and request.strip() else None


def config_with_binding_evidence(
    config: RunnableConfig, state: Mapping[str, object]
) -> RunnableConfig:
    """Carry current checkpointed evidence without trusting stale config sidecars."""
    configurable = dict(config.get("configurable") or {})
    # A resolver selection belongs to one call. Persisted positive bindings
    # carry its proven meaning; another call must resolve its own references.
    had_selection = configurable.pop(SEMANTIC_SELECTED_SOURCES_KEY, None) is not None
    # A private plan clock is an execution owner, never checkpoint authority.
    # Rebuild it from this state at the next plan entry, including after HITL.
    had_clock = configurable.pop(SEMANTIC_PROOF_CLOCK_KEY, None) is not None
    keys = (
        SEMANTIC_VALUE_BINDINGS_KEY,
        SEMANTIC_SOURCE_OBSERVATIONS_KEY,
        SEMANTIC_SOURCE_VALID_AFTER_KEY,
        SEMANTIC_SOURCE_REVISION_KEY,
        SEMANTIC_REGISTRY_PROOFS_KEY,
    )
    if (
        not had_selection
        and not had_clock
        and not any(key in state or key in configurable for key in keys)
    ):
        return config
    bindings = parse_value_bindings(state.get(SEMANTIC_VALUE_BINDINGS_KEY))
    sources = parse_source_observations(state.get(SEMANTIC_SOURCE_OBSERVATIONS_KEY))
    configurable[SEMANTIC_VALUE_BINDINGS_KEY] = [
        binding.model_dump(mode="json") for binding in bindings
    ]
    configurable[SEMANTIC_SOURCE_OBSERVATIONS_KEY] = {
        key: observed.model_dump(mode="json") for key, observed in sources.items()
    }
    cutoff = state.get(SEMANTIC_SOURCE_VALID_AFTER_KEY)
    if isinstance(cutoff, str):
        configurable[SEMANTIC_SOURCE_VALID_AFTER_KEY] = cutoff
    else:
        configurable.pop(SEMANTIC_SOURCE_VALID_AFTER_KEY, None)
    revision = state.get(SEMANTIC_SOURCE_REVISION_KEY)
    configurable[SEMANTIC_SOURCE_REVISION_KEY] = revision if isinstance(revision, str) else None
    proofs = state.get(SEMANTIC_REGISTRY_PROOFS_KEY)
    configurable[SEMANTIC_REGISTRY_PROOFS_KEY] = dict(proofs) if isinstance(proofs, dict) else {}
    return {**config, "configurable": configurable}


def person_names_from_config(config: RunnableConfig) -> frozenset[str]:
    """Read the guard's person names back from a config's configurable.

    Args:
        config: RunnableConfig possibly enriched by config_with_person_names.

    Returns:
        Frozen set of normalized names (empty when the guard has nothing).
    """
    names = (config.get("configurable") or {}).get(FIELD_RESOLVED_PERSON_NAMES) or []
    return frozenset(name for name in names if isinstance(name, str))


# Textual stand-ins for "no value" that a JSON-emitting LLM produces verbatim.
# Compared exactly (case/whitespace-insensitive), never as a substring.
_NULL_PLACEHOLDERS: frozenset[str] = frozenset(
    {"null", "none", "undefined", "nil", "n/a", "na", "nan"}
)


def strip_placeholder_arguments(
    tool_name: str,
    args: Mapping[str, Any],
) -> dict[str, Any]:
    """Drop optional arguments whose value is a textual stand-in for "no value".

    A planner emitting JSON writes ``"location": "null"`` when it means "not
    provided", and every ``if not value`` guard downstream accepts that string:
    prod 2026-07-23 geocoded a city literally named "null" and answered with the
    weather of Cappaghnanool, IE. Removing the argument restores the intended
    behaviour — the tool falls back to its own default (auto-geolocation).

    Deliberately narrow, so a legitimate value is never dropped:

    - only parameters the manifest declares with a ``semantic_type`` (an
      identifier/address/date slot, never free text such as a search query);
    - only parameters the manifest marks as NOT required (a required slot
      holding "null" is a real planning bug and must fail loudly, not silently
      degrade);
    - exact match against :data:`_NULL_PLACEHOLDERS`, so "Nullarbor" or a note
      containing the word "none" is untouched.

    Fail-open like the rest of this module: no manifest, no declared parameter,
    or any registry error leaves the arguments exactly as they were.

    Args:
        tool_name: Tool about to be executed.
        args: Final arguments (after Jinja2 / $steps resolution).

    Returns:
        The arguments, without the placeholder-valued optional parameters.
    """
    if not args:
        return dict(args)

    try:
        manifest = available_manifest(tool_name)
        if manifest is None:
            return dict(args)

        type_registry = get_registry()
        if not len(type_registry):
            load_core_types(type_registry)
        droppable = {
            param.name
            for param in manifest.parameters
            if param.semantic_type
            and not param.required
            and (type_def := type_registry.get(param.semantic_type)) is not None
            and type_def.category != TypeCategory.CONTENT
        }
        if not droppable:
            return dict(args)

        cleaned = dict(args)
        for name in droppable:
            value = cleaned.get(name)
            if isinstance(value, str) and _normalize(value) in _NULL_PLACEHOLDERS:
                del cleaned[name]
                logger.info(
                    "placeholder_argument_dropped",
                    tool_name=tool_name,
                    param_name=name,
                    value_length=len(str(value)),
                )
        return cleaned

    except Exception as exc:
        logger.debug(
            "placeholder_argument_guard_failed_open",
            tool_name=tool_name,
            error=str(exc),
            error_type=type(exc).__name__,
        )
        return dict(args)


@dataclass(frozen=True)
class GuardedValue:
    """One string a guarded parameter receives, where it sits and what it must be."""

    param: ParameterSchema
    path: str
    semantic_type: str
    value: str


def guarded_values(manifest: ToolManifest, args: Mapping[str, Any]) -> Iterator[GuardedValue]:
    """Every string the call hands to a guarded semantic type, in manifest order.

    A parameter typed as a whole and a value annotated inside its schema
    (``x-semantic-type``) are both walked; a union guards only the leaves every
    applicable branch agrees on.

    Args:
        manifest: The tool's manifest.
        args: Final arguments (after Jinja2 / $steps resolution).

    Yields:
        The guarded values, possibly with duplicates.
    """
    for item in semantic_argument_values(manifest, args):
        semantic_type = item.parameter.semantic_type
        if semantic_type in GUARDED_SEMANTIC_TYPES and isinstance(item.value, str):
            yield GuardedValue(item.parameter, item.path, semantic_type, item.value)


def proven_by_binding(
    item: GuardedValue,
    value_bindings: Sequence[SemanticValueBinding],
    account_id: str | None,
    known_sources: Mapping[str, SemanticValueBinding],
) -> bool:
    """Whether a selected canonical field proves the value's role for this account."""
    return value_binding_exempts_collision(
        value_bindings,
        path=item.path,
        value=item.value,
        semantic_type=item.semantic_type,
        consumer_role=item.param.semantic_role,
        account_id=account_id,
        known_sources=known_sources,
    )


def check_semantic_params(
    tool_name: str,
    args: Mapping[str, Any],
    resolved_person_names: Collection[str],
    *,
    value_bindings: Sequence[SemanticValueBinding] = (),
    account_id: str | None = None,
    known_sources: Mapping[str, SemanticValueBinding] | None = None,
) -> SemanticParamViolation | None:
    """Check final tool arguments against the turn's resolved person names.

    Args:
        tool_name: Tool about to be executed.
        args: Final arguments (after Jinja2 / $steps resolution).
        resolved_person_names: Normalized person names for the current turn
            (from :func:`turn_person_names`).
        value_bindings: Canonical fields selected this turn.
        account_id: The account the call runs for.
        known_sources: The source observations the bindings were read from.

    Returns:
        The first violation found, or None when the call is clean (or when
        the guard cannot apply — no manifest, no guarded params, no names).
    """
    if not resolved_person_names or not args:
        return None

    try:
        manifest = available_manifest(tool_name)
        if manifest is None:
            return None

        for item in guarded_values(manifest, args):
            if _normalize(item.value) in resolved_person_names and not proven_by_binding(
                item, value_bindings, account_id, known_sources or {}
            ):
                return SemanticParamViolation(
                    tool_name=tool_name,
                    param_name=item.path,
                    semantic_type=item.semantic_type,
                    value=item.value,
                )
        return None

    except Exception as exc:
        # Fail-open: the guard is a safety net and must never break a valid
        # tool call; an unexpected registry failure is only worth a debug.
        logger.debug(
            "semantic_param_guard_failed_open",
            tool_name=tool_name,
            error=str(exc),
            error_type=type(exc).__name__,
        )
        return None
