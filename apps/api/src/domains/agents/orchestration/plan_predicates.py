"""Pure predicates over an ExecutionPlan — no LLM, no I/O.

Extracted from ``semantic_validator`` (file-size ratchet): these answer
"what does this plan do?" so the validator can decide whether an LLM review is
worth its token cost. They are deterministic and tolerate both the object and
the dict-serialized plan form (LangGraph state round-trips).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from typing import TYPE_CHECKING, Any

from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.utils.shape_agnostic import read_field
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

if TYPE_CHECKING:
    from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep
    from src.domains.agents.registry.catalogue import ToolEffect

# Tool name patterns indicating mutation operations (for tool validation ONLY)
# These match against TOOL NAMES (internal data), not user queries
# Used to verify plan has correct mutation tool when user requests mutation
MUTATION_TOOL_PATTERNS = [
    "create",
    "update",
    "delete",
    "send",
    "reply",
    "forward",
    "remove",
    "add",
    "modify",
]


def approval_is_refused(plan_approved: Any) -> bool:
    """Whether the plan approval state REFUSES execution (ADR-263).

    ``plan_approved`` became three-valued when the approval gate stopped
    reporting ``unknown`` as ``pass``: ``True`` (a verdict was read, or the
    person confirmed during a clarification), ``False`` (an explicit refusal:
    the person cancelled during a clarification) and ``None`` (nobody looked —
    the router resets the flag to it at every turn).

    Only ``False`` refuses. Testing the value for truthiness would make ``None``
    mean "refused", and a plan with no verdict would stop at the response node
    instead of executing — a behaviour change ADR-184 forbids, since a
    validation verdict is not a fact and the router has never read one.

    This is the reading of the reader that RUNS a plan. A reader that SKIPS a
    check on an approval (the semantic validator node, the routing after it)
    tests ``is True``: read through this predicate, ``None`` skipped the
    validation of every fresh turn.

    Args:
        plan_approved: The state value, of any shape (state survives msgpack).

    Returns:
        True only for an explicit refusal.
    """
    return plan_approved is False


def _iter_plan_tools(plan: Any) -> list[str]:
    """List the tool names of a plan, tolerating None / object / dict forms.

    Args:
        plan: ExecutionPlan, its dict form, or None.

    Returns:
        Tool names in step order (steps without a tool are skipped).
    """
    if plan is None:
        return []
    steps = getattr(plan, "steps", None)
    if steps is None and isinstance(plan, dict):
        steps = plan.get("steps")
    tools: list[str] = []
    for step in steps or []:
        tool = getattr(step, "tool_name", None)
        if tool is None and isinstance(step, dict):
            tool = step.get("tool_name")
        if tool:
            tools.append(tool)
    return tools


def _declared_tool_effect(tool_name: str) -> ToolEffect | None:
    """Read the turn; a global write can tighten an unknown, never loosen it."""
    from src.core.constants import MCP_TOOL_NAME_PREFIX
    from src.domains.agents.registry import get_global_registry
    from src.domains.agents.registry.catalogue import ToolManifestNotFound, tool_effect

    manifest = available_manifest(tool_name)
    if manifest is None or manifest.tool_category is None:
        try:
            global_manifest = get_global_registry().get_tool_manifest(tool_name)
        except ToolManifestNotFound:
            global_manifest = None
        if global_manifest is not None and (
            manifest is None or tool_effect(global_manifest) == "write"
        ):
            manifest = global_manifest
    if manifest is not None:
        return tool_effect(manifest)
    return "unknown" if tool_name.startswith(MCP_TOOL_NAME_PREFIX) else None


def _declared_mutation_flag(tool_name: str) -> bool | None:
    """Unknown effects need the same admission safeguards as possible writes."""
    effect = _declared_tool_effect(tool_name)
    return effect != "read" if effect is not None else None


def tool_has_unknown_effect(tool_name: str) -> bool:
    """Whether the offered contract leaves the operation's effects unknown."""
    return _declared_tool_effect(tool_name) == "unknown"


def tool_has_known_write(tool_name: str) -> bool:
    """Whether an intent check may claim the tool writes, rather than might write."""
    effect = _declared_tool_effect(tool_name)
    if effect is not None:
        return effect == "write"
    return any(pattern in tool_name.lower() for pattern in MUTATION_TOOL_PATTERNS)


def tool_makes_an_artefact(tool_name: str) -> bool:
    """Whether the tool makes something FOR the person: a page, an image, a document.

    Its policy says so (``mutation_policy="artefact"``, ADR-263), never its name: an
    artefact changes no record of the person and reaches nobody. It stays a write for the
    net that asks before running an unconverged plan (``tool_is_mutation``, ADR-256 §C);
    it is not an act on the person's data that an intent to mutate has to authorise.
    """
    from src.domains.agents.registry import get_global_registry
    from src.domains.agents.registry.catalogue import ToolManifestNotFound

    manifest = available_manifest(tool_name)
    if manifest is None:
        try:
            manifest = get_global_registry().get_tool_manifest(tool_name)
        except ToolManifestNotFound:
            return False
    return manifest.mutation_policy == "artefact"


def tool_is_mutation(tool_name: str) -> bool:
    """Whether admission must protect against a possible mutation.

    Unknown effects retain the safety net without proving a write intention;
    intent comparisons use ``tool_has_known_write`` instead.

    An explicitly declared catalogue category WINS over ``MUTATION_TOOL_PATTERNS``:
    the patterns are only a heuristic for tools without a manifest, and they
    missed declared mutations whose names carry none of the nine verbs —
    ``cancel_reminder_tool`` (category "delete"), ``edit_image`` and
    ``generate_image`` (category "create"). Being classified read-only removed
    them from the invalid-mutation-plan safety net in ``semantic_validator_node``,
    so an unconverged plan calling them was executed instead of being rerouted
    to a HITL clarification.

    Args:
        tool_name: Tool name to classify.

    Returns:
        True for a known write or unknown effect; names only cover absent manifests.
    """
    declared = _declared_mutation_flag(tool_name)
    if declared is not None:
        return declared

    tool_lower = tool_name.lower()
    return any(pattern in tool_lower for pattern in MUTATION_TOOL_PATTERNS)


def plan_contains_mutation(plan: Any) -> bool:
    """True if ANY step of ``plan`` calls a mutation tool.

    Public helper for the safety net that keeps an INVALID mutation plan from
    being executed by the max-iterations bypass (it is rerouted to a HITL
    clarification instead). Tolerates None and the dict-serialized plan form.

    Args:
        plan: ExecutionPlan, its dict form, or None.

    Returns:
        True when at least one step mutates.
    """
    return any(tool_is_mutation(tool) for tool in _iter_plan_tools(plan))


#: Sentinel telling "the analyzer said nothing" apart from "the analyzer said
#: False". They are NOT the same verdict, and only the second one is evidence.
_ABSENT = object()


def plan_writes_without_write_intent(plan: Any, query_intelligence: Any) -> list[str]:
    """Mutation tools a plan calls while the ANALYZER read no intent to write.

    The mirror image of the "mutation intent but no mutation tool" rule: that
    one catches a plan that under-delivers, this one a plan that acts when
    nobody asked it to. Production 2026-08-01: "de quand date mon dernier appel
    à ma femme ?" produced ``get_contacts_tool`` then ``place_phone_call_tool``
    with objective "vérifier la date du dernier appel" — the user asked WHEN,
    the plan was to phone her and ask. Tool-level HITL would still have required
    a click, but a read question that surfaces "confirm this call?" has already
    broken the user's trust.

    Deliberately conservative on the two axes that could produce noise:

    - it needs an EXPLICIT ``is_mutation_intent=False`` from the analyzer; no
      verdict means no contradiction, so an absent intelligence never fires;
    - it reads a known write declaration (``tool_has_known_write``), so a tool
      whose name carries no CRUD verb — ``place_phone_call_tool`` — is still
      recognised as a write.

    An artefact is never one of them (``tool_makes_an_artefact``). The analysis defines
    its flag as creating, updating, deleting or sending DATA, and reads « make me a page »
    or « generate an image » without it: measured 2026-12-24, dev and production alike,
    eighteen such plans of eighteen were refused as a write nobody asked for, so the
    pipeline could make no page, image or document at all. The flag does not judge what
    changes no record and reaches nobody.

    Args:
        plan: ExecutionPlan, its dict form, or None.
        query_intelligence: QueryIntelligence or its dict form, or None.

    Returns:
        The offending tool names in step order — empty when the plan is
        consistent with the detected intent.
    """
    if query_intelligence is None:
        return []
    # `_ABSENT`, not `False`: a payload that carries NO verdict says nothing
    # about intent, and defaulting it to False would read that silence as "the
    # user only wanted to read" — sending every legitimate action back to the
    # planner. Only an explicit False may contradict a writing plan.
    if isinstance(query_intelligence, dict):
        verdict = query_intelligence.get("is_mutation_intent", _ABSENT)
    else:
        verdict = getattr(query_intelligence, "is_mutation_intent", _ABSENT)
    if verdict is _ABSENT or verdict:
        return []
    return [
        tool
        for tool in _iter_plan_tools(plan)
        if tool_has_known_write(tool) and not tool_makes_an_artefact(tool)
    ]


def _handed_whole(value: object, collections: Collection[str]) -> bool:
    """Whether a parameter's value IS one of these collections, at any depth."""
    if isinstance(value, str):
        return value.strip() in collections
    if isinstance(value, Mapping):
        return any(_handed_whole(inner, collections) for inner in value.values())
    if isinstance(value, list | tuple):
        return any(_handed_whole(inner, collections) for inner in value)
    return False


def whole_collection_read(plan: ExecutionPlan) -> bool:
    """Whether a plan that acts on no record hands one of its collections WHOLE to a read.

    A request about « each » item is owed a ``for_each`` so that no item is dropped, as
    by a plan that reads ``documents[0]`` alone. A read tool handed the whole collection
    (``document_ids: $steps.step_1.document_ids``) drops none: it answers for every item
    in one call.

    Narrow on purpose, since one act on all is not one act for each: the plan may hold
    nothing but declared reads and artefacts (a tool of unknown or undeclared effect keeps
    the demand: standing a safety net down takes proof, never ignorance), and the
    collection must be handed to a READ.

    Args:
        plan: The plan whose steps are inspected.

    Returns:
        True when the plan covers each item of a collection it produces without iterating.
    """
    collections = frozenset(iterable_collections_of(plan))
    read_whole = False
    for step in plan.steps:
        if not step.tool_name:
            continue
        if _declared_tool_effect(step.tool_name) == "read":
            read_whole = read_whole or _handed_whole(step.parameters, collections)
        elif not tool_makes_an_artefact(step.tool_name):
            return False
    return read_whole


def plan_covers_domain(plan: Any, domain: str) -> bool:
    """Tell whether any step of ``plan`` calls a tool of ``domain``.

    The tool's domain comes from its MANIFEST (agent + ``serves_domains``), not
    from its name. Deriving it from the name made ``place_phone_call_tool``
    — whose name starts with ``place_`` — belong to ``places`` and NOT to
    ``telephony``, so the "primary_domain_uncovered" rule fired on every
    single-step call request while staying silent on the plan that genuinely
    dropped the domain (prod 2026-08-01).

    The name convention survives as the fallback for tools with no manifest,
    via ``get_result_key_for_tool``.

    Fail-open: an unknown domain, a plan whose tools are all unregistered (MCP,
    skills, future tools) or any registry error answers True, so the caller
    never acts on coverage it could not establish.

    Args:
        plan: ExecutionPlan (or its dict form) to inspect.
        domain: Domain name from QueryIntelligence (e.g. "weather").

    Returns:
        True when the plan touches the domain, or when coverage cannot be
        established.
    """
    try:
        from src.domains.agents.registry.domain_taxonomy import (
            get_result_key,
            get_result_key_for_tool,
        )
        from src.domains.agents.registry.tool_domain_resolution import tool_serves_domain

        expected_key = get_result_key(domain)
        if not expected_key:
            return True

        resolved_any = False
        for tool in _iter_plan_tools(plan):
            declared = tool_serves_domain(tool, domain)
            if declared is not None:
                resolved_any = True
                if declared:
                    return True
                continue

            # No manifest: fall back to the name convention.
            tool_key = get_result_key_for_tool(tool)
            if tool_key is None:
                # Unresolvable tool: it cannot be proven to miss the domain,
                # so it must not count as evidence either way.
                continue
            resolved_any = True
            if tool_key == expected_key:
                return True

        # Nothing resolvable in the plan -> no evidence: fail open.
        return not resolved_any
    except Exception as exc:
        logger.debug(
            "plan_domain_coverage_check_failed_open",
            domain=domain,
            error=str(exc),
            error_type=type(exc).__name__,
        )
        return True


# Emails on RFC 2606 reserved domains (example.com/org/net, .invalid, .test) are
# ALWAYS fabricated — no real mailbox can live there. Observed in prod
# (2026-07-17): the planner filled attendees=['jane.doe@example.com'] for
# a real contact instead of resolving or omitting. The reserved TLDs are only
# matched as the FINAL label (dot required) so real domains like test.com or
# invalid-prefixed names never false-positive.
_PLACEHOLDER_EMAIL_RE = re.compile(
    r"@(?:[\w-]+\.)*example\.(?:com|org|net)\b|@[\w.-]+\.(?:invalid|test)\b",
    re.IGNORECASE,
)

# An address's local part: what may precede the ``@`` (RFC 5321 bounds it to 64 octets).
_LOCAL_PART_PUNCTUATION = frozenset("._%+-")
_LOCAL_PART_MAX_CHARS = 64

# Free-text parameters where a placeholder address may be QUOTED legitimately
# (e.g. a dictated email body citing example.com) — never flagged.
_FREE_TEXT_PARAM_NAMES = frozenset(
    {"body", "subject", "description", "notes", "content_instruction", "message", "text", "content"}
)


#: The collection of a step whose tool declares nothing: it could be any.
UNDECLARED_COLLECTION = "<collection>"


def iterable_collections_of(plan: ExecutionPlan) -> list[str]:
    """The ``$steps.<id>.<collection>`` references a ``for_each`` could actually walk.

    Args:
        plan: The plan whose steps are inspected.

    Returns:
        Fully-qualified references in step order, e.g.
        ``["$steps.step_1.results"]``. Empty when nothing in the plan can be
        iterated over — in which case demanding a ``for_each`` is unsatisfiable.
    """
    return [reference for step in plan.steps for reference in iterable_collections_of_step(step)]


def iterable_collections_of_step(step: ExecutionStep) -> list[str]:
    """The references a ``for_each`` could walk among what one step produces.

    Reads the catalogue manifests, which ADR-194 made truthful about what an
    execution actually produces — the same source the planner is shown. This is
    what makes the difference between telling the planner to iterate over
    something real and sending it after a key nobody returns.

    Conservative by design, and the asymmetry is the point: a tool with NO
    manifest yields a wildcard entry (``UNDECLARED_COLLECTION``), because standing
    a safety net down requires proof of absence, never mere ignorance.

    Args:
        step: The step whose tool's declared outputs are read.

    Returns:
        Its collections, fully qualified, in the manifest's order.
    """
    from src.domains.agents.registry import get_global_registry
    from src.domains.agents.registry.catalogue import ToolManifestNotFound

    if not step.tool_name:
        return []
    try:
        manifest = get_global_registry().get_tool_manifest(step.tool_name)
    except ToolManifestNotFound:
        # Unknown shape: assume it could iterate rather than disarm the rule.
        return [f"$steps.{step.step_id}.{UNDECLARED_COLLECTION}"]
    # Keep the path DOWN TO the array, only trimming anything below it:
    # `get_route_tool` publishes `route.steps` (an array) under `route` (an object).
    # Reducing to the root would suggest iterating over an object — the very kind of
    # unreachable advice this exists to stop.
    paths = (output.path.split("[")[0] for output in manifest.outputs if output.type == "array")
    return [f"$steps.{step.step_id}.{path}" for path in dict.fromkeys(paths) if path]


def _iter_param_strings(value: Any) -> Iterator[str]:
    """Yield every string nested inside a parameter value (str/list/dict)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _iter_param_strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_param_strings(item)


def _placeholder_addresses(text: str) -> list[str]:
    """Every address of an RFC 2606 reserved domain in a text, local part included.

    The domain is found from its ``@`` (one linear pass); the local part is then read
    backwards over at most what RFC 5321 allows it — never a pattern that rescans a long
    run of characters from each of its positions.
    """
    addresses: list[str] = []
    for match in _PLACEHOLDER_EMAIL_RE.finditer(text):
        start = match.start()
        while start > 0 and match.start() - start < _LOCAL_PART_MAX_CHARS:
            previous = text[start - 1]
            if not (previous.isalnum() or previous in _LOCAL_PART_PUNCTUATION):
                break
            start -= 1
        addresses.append(text[start : match.end()])
    return addresses


def _said(texts: Iterable[str]) -> frozenset[str]:
    """The reserved-domain addresses the person wrote themself, folded (case-blind)."""
    return frozenset(
        address.casefold() for text in texts if text for address in _placeholder_addresses(text)
    )


def _is_fabricated(text: str, said: Collection[str]) -> bool:
    """Whether a text holds a reserved-domain address the person did not write themself.

    Fabricated means invented by the planner. An address the person typed in their
    request is theirs to ask for, however unreal its domain: measured 2026-12-10, a
    request giving such an address was sent to a clarification — « some details do not
    look right ». Their words vouch for the address they wrote — whole, never a part of
    it, never its domain.
    """
    return any(address.casefold() not in said for address in _placeholder_addresses(text))


def detect_placeholder_contacts(plan: ExecutionPlan, said: Iterable[str] = ()) -> list[str]:
    """Find fabricated placeholder emails in MUTATION step parameters.

    Deterministic pre-LLM guard: scans every non-free-text parameter of
    mutation steps for RFC 2606 reserved-domain emails. Read-only steps are
    exempt (no real-world damage, and a search query quoting a placeholder
    must not loop the planner), and so is an address the person wrote themself.

    Args:
        plan: The plan to scan.
        said: The person's request, in every form it is held (the original message,
            its English pivot): what it names was not invented.

    Returns:
        Human-readable findings like ``"step_1.attendees='j.doe@example.com'"``
        (empty list when the plan is clean).
    """
    spoken = _said(said)
    findings: list[str] = []
    for step in plan.steps:
        if not tool_is_mutation(step.tool_name or ""):
            continue
        for param_name, value in (step.parameters or {}).items():
            if param_name.lower() in _FREE_TEXT_PARAM_NAMES:
                continue
            for text in _iter_param_strings(value):
                if _is_fabricated(text, spoken):
                    findings.append(f"{step.step_id}.{param_name}='{text[:60]}'")
    return findings


def _contains_placeholder(value: Any, said: Collection[str] = ()) -> bool:
    """True when any string nested in the value holds an address nobody wrote."""
    return any(_is_fabricated(text, said) for text in _iter_param_strings(value))


def _previous_steps_by_id(previous_plan: Any) -> dict[str, Any]:
    """Index the previous plan's steps by id, whatever shape they came back in.

    After a HITL resume ``plan.steps`` holds mappings rather than
    ``ExecutionStep`` (the serializer does not re-validate nested models — see
    the checkpoint guard), so neither access form can be assumed.
    """
    indexed: dict[str, Any] = {}
    for step in getattr(previous_plan, "steps", None) or []:
        step_id = getattr(step, "step_id", None)
        if step_id is None and isinstance(step, Mapping):
            step_id = step.get("step_id")
        if step_id:
            indexed[str(step_id)] = step
    return indexed


def _restore_step_parameters(
    step: ExecutionStep,
    previous_parameters: Mapping[str, Any],
    skip_parameters: Collection[str],
    said: Collection[str] = (),
) -> list[str]:
    """Repair one mutation step's parameters from the ones it carried before.

    A parameter is rewritten only when it is currently a fabrication AND the
    previous pass held something real for the same name — both conditions
    together are what makes the repair unable to overwrite a change of mind.

    Args:
        step: The step to repair, mutated in place.
        previous_parameters: Same-id, same-tool parameters from the previous plan.
        skip_parameters: Names the previous plan is no longer authoritative on.
        said: The addresses the person wrote, folded (``_said``): one of them is
            no fabrication, and is never rewritten.

    Returns:
        The repaired parameter names, prefixed by the step id.
    """
    # Case-folded on BOTH sides. The free-text exemption already normalized, and
    # comparing the skip list raw next to it would have made `To` repairable
    # while `to` was not — the kind of asymmetry that only shows up in a bug
    # report about one specific tool.
    skipped = {name.lower() for name in skip_parameters}

    restored: list[str] = []
    for name, value in list((step.parameters or {}).items()):
        if name.lower() in _FREE_TEXT_PARAM_NAMES or name.lower() in skipped:
            continue
        if not _contains_placeholder(value, said):
            continue
        candidate = previous_parameters.get(name)
        if candidate is None or _contains_placeholder(candidate, said):
            continue
        step.parameters[name] = candidate
        restored.append(f"{step.step_id}.{name}")
    return restored


def restore_fabricated_parameters(
    plan: ExecutionPlan,
    previous_plan: Any,
    skip_parameters: Collection[str] = (),
    *,
    said: Iterable[str] = (),
) -> list[str]:
    """Put back the value the previous plan carried where one was fabricated.

    The repair half of :func:`detect_placeholder_contacts`, applied BEFORE
    validation (ADR-184: what is mechanically repairable is repaired; what would
    require inventing intent stays an error). Restoring a value the previous
    plan already carried invents nothing — it had already passed validation.

    This cannot overwrite a change of mind. The trigger is not "the parameter
    changed" but "the parameter holds an RFC 2606 reserved-domain address the
    person did not write": no real mailbox lives there, so a planner that puts
    one where the person named none invented it. A real new value is left
    untouched, and so is such an address when the person typed it themself.

    Mirrors the detector on the three axes that matter: mutation steps only,
    free-text parameters are never rewritten (replacing a drafted body would
    destroy what the user wrote), and the person's own words are no fabrication
    (one predicate, ``_is_fabricated``, reads both halves).

    One exception, and it is the caller's to declare: when the user has just
    ANSWERED a clarification about a field, the previous plan is no longer
    authoritative on it — the prompt already drops it for exactly that reason
    (``_extract_preserved_parameters`` excludes the clarified field). Passing
    those names in ``skip_parameters`` keeps the repair from re-imposing an
    answer the user has since replaced.

    Args:
        plan: The freshly generated plan, repaired in place.
        previous_plan: The plan of the same turn before the replan, in either
            object or checkpoint-restored mapping form. None when there is none.
        skip_parameters: Parameter names the previous plan no longer speaks for,
            typically the ones behind the field being clarified.
        said: The person's request, in every form it is held (the original message,
            its English pivot).

    Returns:
        The repaired locations as ``"step_id.parameter"``, for the caller to log
        and count. Empty when nothing was repairable — the plan then reaches the
        guard unchanged and is rejected as before.
    """
    if previous_plan is None:
        return []

    previous_steps = _previous_steps_by_id(previous_plan)
    if not previous_steps:
        return []

    spoken = _said(said)
    restored: list[str] = []
    for step in plan.steps:
        if not tool_is_mutation(step.tool_name or ""):
            continue
        previous = previous_steps.get(str(step.step_id))
        if previous is None or read_field(previous, "tool_name") != step.tool_name:
            continue
        previous_parameters = read_field(previous, "parameters") or {}
        restored.extend(
            _restore_step_parameters(step, previous_parameters, skip_parameters, spoken)
        )

    return restored


__all__ = [
    "MUTATION_TOOL_PATTERNS",
    "detect_placeholder_contacts",
    "iterable_collections_of",
    "restore_fabricated_parameters",
    "plan_contains_mutation",
    "plan_writes_without_write_intent",
    "plan_covers_domain",
    "tool_is_mutation",
    "tool_makes_an_artefact",
    "whole_collection_read",
]
