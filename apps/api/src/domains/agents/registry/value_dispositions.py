"""Reasons shared by public values that are neither an ontology entity nor a relation.

A disposition is maintenance metadata for the semantic census
(``scripts/audit/semantic_contracts.py``): a model never reads it, because
``schema_projection.model_schema`` withholds it from every published schema,
and the planner catalogue renders none. Declaring one therefore costs no
prompt token. It says why a value creates no binding: a count, a bound or a
free text is never a reference to an object.

One reason per recurring kind of value keeps every family's declarations alike;
a value whose reason is particular to its tool declares its own beside it.
"""

from typing import Final

from src.domains.agents.registry.value_contracts import SemanticDisposition

#: A call's own verdict: it says how the call went, it names no object.
OUTCOME_FLAG: Final = SemanticDisposition(
    "control", "Whether the call succeeded; an outcome, never an object"
)

#: An exact figure about the result itself (ADR-185).
EXACT_COUNT: Final = SemanticDisposition(
    "description", "Exact number of items the result holds or matches"
)

#: A list or record whose own fields carry their meanings, one by one.
RESULT_COLLECTION: Final = SemanticDisposition(
    "description", "Container of returned items; each field beneath declares its own meaning"
)

#: Whether a result was cut, said beside the exact figures (ADR-185).
CUT_FLAG: Final = SemanticDisposition(
    "description", "Whether more items matched than the result lists"
)

#: How many items a read may return.
RESULT_BOUND: Final = SemanticDisposition(
    "control", "Upper bound on how many items this read returns"
)

#: Free words a search matches; they designate nothing by themselves.
FREE_QUERY: Final = SemanticDisposition(
    "control", "Free search text matched by the tool; never an identifier"
)

#: Words a person reads or a write carries: content, never a reference.
CONTENT_TEXT: Final = SemanticDisposition(
    "description", "Human-readable text carried as content; never a reference to an object"
)

#: A switch selecting how the tool behaves for this call.
BEHAVIOUR_SWITCH: Final = SemanticDisposition(
    "control", "Selects how this call behaves; names no object"
)

#: A display label the person reads beside an object; the object has its own identity.
DISPLAY_LABEL: Final = SemanticDisposition(
    "description", "Display label shown to the person; the object keeps its own identity"
)

#: The confirmation workflow's own envelope (HITL), opened by its card.
CONFIRMATION_ENVELOPE: Final = SemanticDisposition(
    "control", "Confirmation workflow envelope; the person acts on it through its card"
)

#: A tool's whole UI-shaped request, exclusive with its legacy fields.
UI_REQUEST: Final = SemanticDisposition(
    "control", "Whole UI-shaped request, exclusive with legacy fields; each field is declared"
)

#: A provider's continuation of the same read, opaque to everyone else.
PAGE_CURSOR: Final = SemanticDisposition(
    "control", "Opaque continuation token of the same read; never an identifier"
)

#: A figure the provider estimates: said as such, never as an exact count (ADR-185).
PROVIDER_ESTIMATE: Final = SemanticDisposition(
    "description", "The provider's own estimate of matches, never an exact count"
)

#: The items a batch act could not change, each with its error code (ADR-303).
PARTIAL_FAILURES: Final = SemanticDisposition(
    "description", "Items the act could not change, each with its error code"
)

#: The items a batch act changed.
CHANGED_ITEMS: Final = SemanticDisposition("description", "Items the act changed")

#: Which part of a long content one read serves, of how many.
READ_PART: Final = SemanticDisposition(
    "control", "Which part of one long content this read serves; names no other object"
)

#: What a person asks LIA's writer to say: the instruction, never the words sent.
WRITING_INSTRUCTION: Final = SemanticDisposition(
    "description", "What LIA's writer is asked to say; an instruction, never the words sent"
)

__all__ = [
    "BEHAVIOUR_SWITCH",
    "CHANGED_ITEMS",
    "CONFIRMATION_ENVELOPE",
    "CONTENT_TEXT",
    "CUT_FLAG",
    "DISPLAY_LABEL",
    "EXACT_COUNT",
    "FREE_QUERY",
    "OUTCOME_FLAG",
    "PAGE_CURSOR",
    "PARTIAL_FAILURES",
    "PROVIDER_ESTIMATE",
    "READ_PART",
    "RESULT_BOUND",
    "RESULT_COLLECTION",
    "UI_REQUEST",
    "WRITING_INSTRUCTION",
]
