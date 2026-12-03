"""Calendar selection parameter shared by the event catalogue contracts."""

from src.domains.agents.registry.catalogue import ParameterSchema

_CALENDAR_ID_PARAM = ParameterSchema(
    name="calendar_id",
    type="string",
    required=False,
    description="Target calendar. Accepts 'primary', a specific ID, or a human name (e.g., 'Famille') resolved by backend.",
    semantic_type="calendar_id",
)
