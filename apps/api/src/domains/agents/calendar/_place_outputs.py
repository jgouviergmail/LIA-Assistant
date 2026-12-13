"""Where an event takes place, as its card declares it (ADR-335 amendment 2026-12-06).

Two fields, one meaning each. The label is the calendar's text as entered (a room, a
venue, a link): shown, never chained as a place. ``where`` is the ONE door to the
event's place, filled on every calendar: the label, then the structured address when the
calendar declares one (``core.place_text``) — a ``physical_address``, the ontology's
« postal address or location description », which the consumer resolves or says it
cannot, so a free entry naming its city resolves. A calendar's structured address is
no field of its own: a plan is written before it knows which calendar answers, and a
field only some calendars fill is a chain that breaks on the others (decision 14).
"""

from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.registry.output_declarations import place_text_output

EVENT_PLACE_OUTPUTS: tuple[OutputFieldSchema, ...] = (
    OutputFieldSchema(
        path="events[].location",
        type="string",
        nullable=True,
        description="Location label as entered: a room, a venue or a meeting link; shown, not chained as a place",
        semantic_type="Text",
    ),
    place_text_output("events"),
)
