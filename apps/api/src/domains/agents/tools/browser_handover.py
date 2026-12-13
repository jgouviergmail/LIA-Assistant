"""A page handed to the person, as a draft: asked by the task, answered by their own hands.

The browser agent stops on a sign-in or a human check and hands the page over
(``browser_request_takeover_tool``, ADR-403). The task hands that up as ONE
``BROWSER_TAKEOVER`` draft — the card of the waiting request: its site, why, until when,
never the page's address. The person answers by taking the page and giving it back, and the
SAME task then goes on (``call_resume``, ADR-059 amendment (k)): a takeover is a pause of its
journey, never the end of the turn.

Nothing of LIA's happens meanwhile. The executor below performs no act: it ends the request
and releases the page, which is why no effect is claimed for it
(``drafts.models.PERSONS_OWN_ACTS``; the register holds LIA's acts, ADR-263).

The answer is the person's own ACT. The executor succeeds only on what the server saw — the
live view of the request ended « done » (``drafts.own_acts.person_acted``) — never on the
answer's wording: a « yes » typed or spoken beside the card gives no page back.
"""

from __future__ import annotations

from typing import Any

import structlog

from src.domains.agents.browser.takeover import TakeoverRequest, close_request
from src.domains.agents.data_registry.merge import merge_registry_items_into
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.drafts.own_acts import person_acted
from src.domains.agents.orchestration.step_results import drafts_of
from src.domains.agents.tools.browser_commitments import page_waits_no_more

__all__ = [
    "drafts_for_handover",
    "execute_browser_takeover_draft",
    "release_browser_takeover_draft",
]

logger = structlog.get_logger(__name__)

#: The tool that hands the draft up: the confirmation queue names it.
_SOURCE_TOOL = "browser_task_tool"


def drafts_for_handover(
    request: TakeoverRequest, language: str | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The draft of a page the task handed to the person, with the registry item its card reads.

    Args:
        request: The waiting request the browser agent opened.
        language: The language of the card.

    Returns:
        The draft for ``pending_drafts`` — its content is the request's card, never the
        page's address — and its registry items.
    """
    from src.domains.agents.drafts.service import DraftService

    output = DraftService().create_draft(
        draft_type=DraftType.BROWSER_TAKEOVER,
        content=request.to_card(),
        source_tool=_SOURCE_TOOL,
        user_language=language,
    )
    registry: dict[str, Any] = {}
    merge_registry_items_into(registry, output.registry_updates)
    return drafts_of(output, _SOURCE_TOOL, None), registry


async def execute_browser_takeover_draft(
    draft_content: dict[str, Any], user_id: Any, deps: Any
) -> dict[str, Any]:
    """The person gave the page back: the request ends, and the page waits for them no more.

    No act of LIA's: the person signed in, or passed the check, with their own hands. The
    task that handed the page reads it again itself when it goes on — nothing of the page
    is returned here, its address least of all.

    Success is the server's own attestation, read before the request ends. An answer no
    live view backs is a failure: the task is told the page was not taken, never that the
    person acted. Either way the request ends and the page is released — nobody comes back
    to it in this run.

    Args:
        draft_content: The draft (``drafts_for_handover``): the request's card.
        user_id: The person (the executors' shared contract; the page is the run's).
        deps: Unused.

    Returns:
        The executors' dict: ``success``, with the site and why the page had been handed
        when it was given back.
    """
    reason = str(draft_content.get("reason") or "")
    given_back = await person_acted(DraftType.BROWSER_TAKEOVER.value, draft_content)
    await _ended(draft_content)
    if not given_back:
        logger.info("browser_takeover_not_given_back", reason=reason)
        return {"success": False}
    logger.info("browser_takeover_handed_back", reason=reason)
    return {"success": True, "site": str(draft_content.get("site") or ""), "reason": reason}


async def release_browser_takeover_draft(draft_content: dict[str, Any]) -> None:
    """The person will not take the page: the request ends, the page waits no more.

    Args:
        draft_content: The refused draft (``drafts_for_handover``).
    """
    await _ended(draft_content)
    logger.info("browser_takeover_declined", reason=str(draft_content.get("reason") or ""))


async def _ended(draft_content: dict[str, Any]) -> None:
    """Release the page the request held, then end the request (a ticket opens it no more).

    Neither can fail the person's answer: releasing the page is local, and a record the
    store cannot end now ends by its own deadline (``close_request``).
    """
    page_waits_no_more()
    takeover_id = str(draft_content.get("takeover_id") or "")
    if takeover_id:
        await close_request(takeover_id)
