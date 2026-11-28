"""Shared source reference resolution and local-date normalization for legacy tool arguments.

Four words of a legacy call are NAMES the service resolves — who holds the
ticket, which ticket it is a step of, which category it is filed under, and
which tickets it comes after — and two are local dates. Everything else
travels untouched.

The category is resolved among the ACTOR's own categories, never the ticket
owner's: a holder who names one is refused the same way whether or not the
owner has a category called that, so the refusal says nothing about somebody
else's board. « No category » has no keyword — a keyword would collide with a
category called that — and is said with ``clear_category``.

The tickets an order names are resolved in the ACTOR's sight for the same
reason: a holder who names one learns nothing of the owner's other tickets,
and the source refuses a holder's order whatever it names. « No order » is an
EMPTY list, which is not « the order was not mentioned ».
"""

from uuid import UUID

from src.core.time_utils import normalize_user_datetime
from src.domains.workboard.link_service import refuse_oversized_order
from src.domains.workboard.service import WorkboardService


async def _order_ids(service: WorkboardService, reader_id: UUID, after: object) -> list[UUID]:
    """The tickets a legacy order names, each by id or exact title.

    Args:
        service: The workboard service — it owns the resolution.
        reader_id: Whose sight a reference is resolved in.
        after: What the model gave.

    Returns:
        One ticket id per distinct reference, in the order given.

    Raises:
        ValueError: Anything but a list of strings.
        ValidationError: More references than a ticket may come after, or an
            ambiguous title (stable codes).
        ResourceNotFoundError: A reference that names nothing in sight.
    """
    if not isinstance(after, list) or not all(isinstance(name, str) for name in after):
        raise ValueError("A legacy order is a list of ticket references")
    names = list(dict.fromkeys(after))
    # Before any lookup: a list past the bound is refused, not resolved.
    refuse_oversized_order(len(names))
    return [(await service.resolve_reference(reader_id, name)).id for name in names]


async def normalize_workboard_legacy(
    service: WorkboardService,
    owner_id: UUID,
    zone: str,
    values: dict[str, object],
    *,
    actor_id: UUID | None = None,
) -> dict[str, object]:
    """Turn the legacy words of a ticket tool into the source schema's fields.

    Args:
        service: The workboard service — it owns every resolution.
        owner_id: The ticket's owner: whose connections and tickets are read.
        zone: The user's timezone, for the local dates.
        values: The legacy fields the model gave.
        actor_id: Who is asking, when it is not the owner — whose categories
            a ``category`` name is read among.

    Returns:
        The fields as ``TicketCreate`` / ``TicketUpdate`` name them.

    Raises:
        ValueError: A reference that is not a string, or an order that is not
            a list of them.
        ValidationError: A name the service does not find (stable code).
        ResourceNotFoundError: A ticket named that is not in sight.
    """
    values = dict(values)
    assignee = values.pop("assignee", None)
    parent = values.pop("parent_ticket", None)
    category = values.pop("category", None)
    after = values.pop("after", None)
    references = (assignee, parent, category)
    if any(value is not None and not isinstance(value, str) for value in references):
        raise ValueError("Legacy assignee, parent and category references require strings")
    if isinstance(assignee, str):
        keyword = assignee.strip().lower()
        if keyword in {"me", "lia"}:
            values["assignee"] = keyword
        else:
            values["assignee_user_id"] = await service.resolve_connected_user_id(
                owner_id, assignee.strip()
            )
    if isinstance(parent, str):
        values["parent_id"] = (await service.resolve_reference(owner_id, parent)).id
    if isinstance(category, str):
        values["category_id"] = await service.categories.own_named(actor_id or owner_id, category)
    if after is not None:
        values["after"] = await _order_ids(service, actor_id or owner_id, after)
    for field in ("start_at", "due_at"):
        value = values.get(field)
        if isinstance(value, str):
            values[field] = normalize_user_datetime(value, zone)
    return values
