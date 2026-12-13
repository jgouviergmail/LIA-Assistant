"""What attests that the person did what a draft of theirs asked (``PERSONS_OWN_ACTS``).

Some drafts ask nothing of LIA: the person takes a browser page, acts on it with their own
hands and gives it back (ADR-403). Such a draft is answered BY THAT ACT, never by a word: a
« yes » typed or spoken beside the card proves nothing, and resuming on it would tell a model
the person acted when they did not.

ONE door says whether the server itself saw the act (:func:`person_acted`). It is read where
the answer is admitted (``hitl_dispatch_node``: an unattested « confirm » leaves the card in
place and says how it is answered) and where it is executed (the draft's executor: success
rests on the attestation, never on the answer's wording).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Final

from src.domains.agents.browser import takeover
from src.domains.agents.drafts.models import PERSONS_OWN_ACTS, DraftType

__all__ = ["ATTESTED_BY", "person_acted"]


async def _page_given_back(content: Mapping[str, Any]) -> bool:
    """A handed page: the live view of its request ended « done » (``takeover_router``)."""
    return await takeover.given_back(str(content.get("takeover_id") or ""))


#: What the server saw of each person's own act, given the draft's content. Complete over
#: ``PERSONS_OWN_ACTS`` — an own act nothing attests could never be answered.
ATTESTED_BY: Final[Mapping[DraftType, Callable[[Mapping[str, Any]], Awaitable[bool]]]] = {
    DraftType.BROWSER_TAKEOVER: _page_given_back,
}

if set(ATTESTED_BY) != set(PERSONS_OWN_ACTS):
    # Refuses the import, hence the boot: the dispatch node and the executors read this door.
    raise RuntimeError(
        "drafts.own_acts.ATTESTED_BY must declare exactly drafts.models.PERSONS_OWN_ACTS"
    )


async def person_acted(draft_type: str, content: Mapping[str, Any]) -> bool:
    """Whether the server saw the person do what this draft asked of them.

    Fail-closed: a draft that is not the person's own act, or one nothing attests, is not
    « done by the person » — whatever the answer given beside its card says.

    Args:
        draft_type: The draft's type, as a record names it.
        content: The draft's content (what its card showed).

    Returns:
        True only on the server's own attestation of the act.
    """
    seen = next((check for kind, check in ATTESTED_BY.items() if kind.value == draft_type), None)
    return seen is not None and await seen(content)
