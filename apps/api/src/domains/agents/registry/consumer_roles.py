"""The roles consumer parameters declare, family by family (ADR-335 amendment).

A role says what a parameter takes: a value chained into it must mean that, as the
ontology relates it from the entity read, or it is refused before execution with the
fields that pass (``plan_link_check``) and, as a last net, at execution (the guard). A
value the plan writes itself is the request's, never judged.

Owner decision 2026-12-06: formalise each link's meaning, family by family, without a
regression or a misreading. A role sits where a value situates the act: a place, a
recipient's address. An identifier, an instant, a name or a label keeps its structural
admission (ADR-335 amendment 2026-11-30): its exact type already names what it
designates, and a role would hold it to a reading proof that refuses the earlier and
nested sources the doctrine admits (``test_situated_identifier_transport``,
``test_nested_sms_execution``). A tool resolving a name or a number itself (an SMS, a
call) takes the person's words. Every parameter of a type a role judges declares that
role (``registry_integrity.role_coverage_errors``, at boot).

Places: a chained place is a place of the entity read — its ``where``, its address or
its locality (a route to a town and a search near it are requests the tools serve, so
the role refuses what is no place, never a place a tool resolves). Where the tool reads
an empty value as the person's own position, the role says so, and the planner reads it.

E-mail addresses: a chained address is one the ontology relates to the entity read — a
contact's, a mail's sender, a meeting's attendee, a file's owner. A tool that resolves a
contact's NAME itself still receives a name the plan writes; a chained name is refused,
its address named instead: the same person, without a lookup that can choose another.
"""

from pydantic import Field
from pydantic.json_schema import JsonDict

from src.domains.agents.registry.value_contracts import ImplicitSubject, SemanticFieldRole

_PLACE_TYPES = ("physical_address", "locality")

PLACE = SemanticFieldRole(role="location", accepted_types=_PLACE_TYPES)
PLACE_OR_OWN_POSITION = SemanticFieldRole(
    role="location",
    accepted_types=_PLACE_TYPES,
    empty_means=ImplicitSubject.OWN_POSITION,
)
# The items of a list of places: each stop is judged as one place (a container's role is
# never inherited by its items, ``manifest_semantics``). The manifest's item schema and
# the tool's own item annotation carry the same words: a nested role is published from
# the callable's native schema (``semantic_role_projection``).
# Spelled as JSON for the schema; ``test_place_consumer_roles`` holds it equal to PLACE.
PLACE_ITEM_ANNOTATIONS: JsonDict = {
    "x-semantic-type": "physical_address",
    "x-semantic-role": {"role": "location", "accepted_types": ["physical_address", "locality"]},
}
PLACE_LIST_ITEMS: dict[str, object] = {"type": "string", **PLACE_ITEM_ANNOTATIONS}
PLACE_ITEM = Field(json_schema_extra=PLACE_ITEM_ANNOTATIONS)
# What a planner reads beside every place a step takes.
CHAIN_A_PLACE = (
    "To use a person, an event or a place an earlier step read, chain its `where`, its "
    "address or its city, never its name or label."
)

EMAIL = SemanticFieldRole(role="email", accepted_types=("email_address",))
# What a planner reads beside every e-mail address a step takes.
CHAIN_AN_EMAIL = (
    "To reach a person an earlier step read, chain their e-mail address field, never their name."
)
