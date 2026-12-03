"""Location parameter shared by weather and environment catalogue contracts."""

from src.domains.agents.registry.catalogue import ParameterSchema
from src.domains.agents.registry.value_contracts import SemanticFieldRole

_LOC_PARAM = ParameterSchema(
    name="location",
    type="string",
    required=False,  # Optional: auto-detected (browser > last-known > home, ADR-219)
    description=(
        "City name (e.g. 'Paris, FR', 'London, UK'). "
        "Leave EMPTY to use the user's position (browser GPS, else their "
        "fresh last-known position, else home address). "
        "NEVER ask user for location - use auto-detection if not specified. "
        "For weather at a CALENDAR EVENT, use the event's location field."
    ),
    semantic_type="locality",
    semantic_role=SemanticFieldRole(
        role="location",
        accepted_types=("physical_address",),
        entity_types=("Place", "Contact", "CalendarEvent"),
        predicates=("address", "locality", "location"),
        entity_predicates=(
            ("Place", "address"),
            ("Place", "locality"),
            ("Contact", "address"),
            ("CalendarEvent", "location"),
        ),
    ),
)
