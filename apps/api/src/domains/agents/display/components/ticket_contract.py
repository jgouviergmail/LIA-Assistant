"""A ticket's contract and its order, on its card (lot 29).

What a full read of a ticket received beyond its row: the points it must reach
(« Terminé quand… »), what the last check found for each, and the tickets it
comes after. Three rules of the deterministic cards (ADR-332) hold here:

- **a received fact is shown whole and never invented.** The points are the
  owner's lines; a status, an outcome or a column the card has no word for is
  left out, never printed as a raw code;
- **somebody's words stay words:** a criterion, a proof, a question and a
  title are escaped, whoever wrote them — the owner or a model;
- **nothing to say draws nothing:** no heading over an empty list.
"""

from collections.abc import Mapping

from src.core.i18n_drafts import label_separator
from src.domains.agents.display.components.base import (
    RenderContext,
    escape_html,
    render_d_item,
    render_section_header,
)
from src.domains.agents.display.components.card_content import render_text_content
from src.domains.agents.display.ticket_contract_labels import (
    TermsLabel,
    contract_outcome_label,
    criterion_status_label,
    terms_label,
)
from src.domains.agents.display.ticket_labels import ticket_status_label
from src.domains.agents.display.values import list_values, nonnegative_integer, scalar_text
from src.domains.workboard.constants import TicketStatus
from src.domains.workboard.contract import (
    ContractOutcome,
    CriterionStatus,
    UnverifiedReason,
    criteria_of,
)


def _counted(key: TermsLabel, count: int, icon: str, ctx: RenderContext) -> str:
    """One caption and its exact figure, the figure beside the words."""
    words = f"{terms_label(key, ctx.language)}{label_separator(ctx.language)}{count}"
    return render_d_item(icon, escape_html(words))


def _criterion(criterion: Mapping[str, object], ctx: RenderContext) -> str:
    """One point of the contract: what was found, the point, the proof."""
    status = scalar_text(criterion.get("status"))
    mark = ""
    if status in CriterionStatus:
        found = criterion_status_label(CriterionStatus(status), ctx.language)
        mark = f"<strong>{escape_html(found)}</strong>{label_separator(ctx.language)}"
    return (
        f"<li>{mark}{escape_html(scalar_text(criterion.get('text')))}"
        f"{render_text_content(criterion.get('evidence'))}</li>"
    )


def _outcome(verdict: Mapping[str, object], ctx: RenderContext) -> str:
    """What the last check decided, and the question it asks — a blocker's."""
    outcome = scalar_text(verdict.get("outcome"))
    if outcome not in ContractOutcome:
        return ""
    reason = scalar_text(verdict.get("reason"))
    said = contract_outcome_label(
        ContractOutcome(outcome),
        UnverifiedReason(reason) if reason in UnverifiedReason else None,
        ctx.language,
    )
    # Only a blocker carries a question; an empty one draws nothing.
    return render_d_item("fact_check", escape_html(said)) + render_text_content(
        verdict.get("question")
    )


def render_ticket_contract(data: Mapping[str, object], ctx: RenderContext) -> str:
    """The contract of a ticket and its last check, or nothing.

    Args:
        data: The card's payload: ``done_when``, ``close_when_met`` and the
            last verdict under ``contract``.
        ctx: The reader's language and timezone.

    Returns:
        The section's markup; empty for a ticket with no contract.
    """
    received = data.get("contract")
    verdict: Mapping[str, object] = received if isinstance(received, dict) else {}
    judged = [
        criterion
        for criterion in list_values(verdict.get("criteria"))
        if isinstance(criterion, dict) and scalar_text(criterion.get("text"))
    ]
    # Judged points when the check judged any; else the owner's own lines.
    rows = [_criterion(criterion, ctx) for criterion in judged] or [
        f"<li>{escape_html(point)}</li>"
        for point in criteria_of(scalar_text(data.get("done_when")))
    ]
    if not rows:
        return ""
    closes = (
        render_d_item("done_all", escape_html(terms_label("closes_when_met", ctx.language)))
        if data.get("close_when_met") is True
        else ""
    )
    return (
        render_section_header(terms_label("done_when", ctx.language), "task_alt", "indigo")
        + '<ul class="lia-ticket-items">'
        + "".join(rows)
        + "</ul>"
        + _outcome(verdict, ctx)
        + closes
    )


def _side(order: Mapping[str, object], key: TermsLabel, icon: str, ctx: RenderContext) -> str:
    """The tickets on one side of the order: those named, then those only counted."""
    rows: list[str] = []
    for ticket in list_values(order.get(key)):
        if not isinstance(ticket, dict) or not (title := scalar_text(ticket.get("title"))):
            continue
        status = scalar_text(ticket.get("status"))
        column = (
            f" — {escape_html(ticket_status_label(TicketStatus(status), ctx.language))}"
            if status in TicketStatus
            else ""
        )
        rows.append(f"<li><strong>{escape_html(title)}</strong>{column}</li>")
    # Past the list: how many more in sight, then how many out of sight —
    # two exact counts, never one figure for both.
    more = nonnegative_integer(order.get(f"{key}_more")) or 0
    hidden = nonnegative_integer(order.get(f"{key}_hidden")) or 0
    if not rows and not more and not hidden:
        return ""
    return (
        render_section_header(terms_label(key, ctx.language), icon, "indigo")
        + (f'<ul class="lia-ticket-items">{"".join(rows)}</ul>' if rows else "")
        + (_counted("more", more, "more_horiz", ctx) if more else "")
        + (_counted("hidden", hidden, "visibility_off", ctx) if hidden else "")
    )


def render_ticket_order(data: Mapping[str, object], ctx: RenderContext) -> str:
    """The order around a ticket, or nothing.

    A full read names the tickets on both sides; a listing only knows how many
    OPEN tickets the ticket still waits on.

    Args:
        data: The card's payload: ``order`` for a full read, ``waits_on`` for a
            listed ticket.
        ctx: The reader's language and timezone.

    Returns:
        The markup; empty for a ticket that waits on nothing and holds nothing.
    """
    received = data.get("order")
    order: Mapping[str, object] = received if isinstance(received, dict) else {}
    waits = nonnegative_integer(data.get("waits_on")) or 0
    return (
        (_counted("waits_on", waits, "hourglass_top", ctx) if waits else "")
        + _side(order, "comes_after", "low_priority", ctx)
        + _side(order, "followed_by", "arrow_forward", ctx)
    )
