"""Location parameter shared by weather and environment catalogue contracts."""

from src.domains.agents.registry.catalogue import ParameterSchema
from src.domains.agents.registry.consumer_roles import CHAIN_A_PLACE, PLACE_OR_OWN_POSITION

# ONE text for the planner's catalogue AND the tools' schemas (the ReAct loop binds
# the schema): the meaning the guard enforces is published to both producers (ADR-184).
LOCATION_DESCRIPTION = (
    "A city, a postal address or a venue with its city (e.g. 'Paris, FR', "
    "'10 rue de Rivoli, Paris'). Leave EMPTY for the user's own position (browser "
    "GPS, else their fresh last-known position, else home address) - NEVER ask the "
    f"user for it. {CHAIN_A_PLACE}"
)

_LOC_PARAM = ParameterSchema(
    name="location",
    type="string",
    required=False,  # Optional: auto-detected (browser > last-known > home, ADR-219)
    description=LOCATION_DESCRIPTION,
    semantic_type="locality",
    # The role every place consumer declares (``registry/consumer_roles``): a chained
    # value is a place of the entity read, which the tool geocodes or says it cannot.
    # An empty value means the person's own position (the implicit cascade), so a
    # chained field left empty is refused unless its card IS that position.
    semantic_role=PLACE_OR_OWN_POSITION,
)
