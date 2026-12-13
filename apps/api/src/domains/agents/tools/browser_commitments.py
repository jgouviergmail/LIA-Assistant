"""A browser commitment as a draft: held during the task, confirmed by the person, then sent.

The browser agent stops before an act that carries something of the person
(``infrastructure/browser/stakes.py``, owner decision Q1): the page tool holds it on the
session, the task hands it up as ONE ``BROWSER_COMMITMENT`` draft per act (the pipeline shows
them one at a time, ADR-288), and the confirmed draft's executor sends it — on the same page,
once its fingerprint (page, form, values, control) is still what the card showed, as the act
the person confirmed (``post_net.py``). A site a contact of theirs was sent to holds it from
then on: the context acts under their account there. The effect is claimed and closed by the
draft gate (``gated_executor``), never here (ADR-263).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import urldefrag, urlsplit

import structlog

from src.core.browser_scope import BrowserScope
from src.core.i18n import resolve_language
from src.core.i18n_drafts import get_browser_commitment_stale_message
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.data_registry.merge import merge_registry_items_into
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.orchestration.step_results import drafts_of
from src.infrastructure.browser.commitments import Commitment, CommitmentHeld
from src.infrastructure.browser.errors import BrowserRefusal
from src.infrastructure.browser.post_net import HeldSend, PostIdentity

if TYPE_CHECKING:
    from src.infrastructure.browser.models import PageSnapshot
    from src.infrastructure.browser.session import BrowserSession

logger = structlog.get_logger(__name__)

#: The tool that hands the drafts up: the confirmation queue names it.
_SOURCE_TOOL = "browser_task_tool"


def drafts_for(
    held: list[tuple[str | None, Commitment]], language: str | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One draft per act the task held, with the registry items its cards read.

    Args:
        held: The session's held acts (the element's reference, None for the focused
            field, and what the act commits).
        language: The language of the cards.

    Returns:
        The drafts for ``pending_drafts``, and their registry items.
    """
    from src.domains.agents.drafts.service import DraftService

    service = DraftService()
    drafts: list[dict[str, Any]] = []
    registry: dict[str, Any] = {}
    for ref, commitment in held:
        output = service.create_draft(
            draft_type=DraftType.BROWSER_COMMITMENT,
            content={
                "site": urlsplit(commitment.url).hostname or commitment.url,
                "url": commitment.url,
                "label": commitment.label,
                "method": commitment.method,
                "action": commitment.action,
                "fields": [list(pair) for pair in commitment.fields],
                "ref": ref,
                "enter": commitment.enter,
                "fingerprint": commitment.fingerprint,
                "body_digest": commitment.body_digest,
                "kind": commitment.kind,
                "reasons": list(commitment.reasons),
            },
            source_tool=_SOURCE_TOOL,
            user_language=language,
        )
        drafts.extend(drafts_of(output, _SOURCE_TOOL, None))
        merge_registry_items_into(registry, output.registry_updates)
    return drafts, registry


async def execute_browser_commitment_draft(
    draft_content: dict[str, Any], user_id: Any, deps: Any
) -> dict[str, Any]:
    """Send the confirmed form, on the page the card showed, once and only if unchanged.

    Args:
        draft_content: The draft (``drafts_for``): reference, fingerprint, what it sends.
        user_id: The acting person (the executors' shared contract; the scope is read
            from the run, where the discussion's browser session lives).
        deps: Unused: the browser is reached through its pool.

    Returns:
        The executors' dict: ``success``, and the page reached or what stopped it.
    """
    from src.infrastructure.browser.pool import get_browser_pool

    language = resolve_language()
    stale = {"success": False, "error": get_browser_commitment_stale_message(language)}
    context = runtime_context_if_running()
    if context is None or context.runtime_id is None:
        return stale
    pool = await get_browser_pool()
    session = await pool.acquire_session(
        BrowserScope(context.user_id, context.runtime_id), language, context.timezone
    )
    async with session.task_lock, session.action_lock:
        try:
            snapshot = await _replay(session, draft_content)
        except BrowserRefusal, CommitmentHeld:
            snapshot = None  # the element went with its page, or the page posted another form
        finally:
            session.await_person(0)  # answered: the page need wait no more
        if snapshot is not None and "contact" in (draft_content.get("reasons") or ()):
            # The site now holds a way to reach the person: what the agent sends there next
            # is sent in their name (a second step of the same order asks again).
            await session.grant_account(str(draft_content.get("url") or ""))
            await session.grant_account(str(draft_content.get("action") or ""))
    if snapshot is None:
        logger.info("browser_commitment_stale")
        return stale
    logger.info("browser_commitment_sent", enter=bool(draft_content.get("enter")))
    # The page reached, by its address and title: its text is a third party's and stays out.
    return {"success": True, "url": snapshot.url, "title": snapshot.title}


async def release_browser_commitment_draft(draft_content: dict[str, Any]) -> None:
    """The person declined the act: the page it stood on waits for them no more.

    The mirror of the executor's last gesture (``await_person(0)``): the page is kept for
    an answer, and a refusal is one.

    Args:
        draft_content: The refused draft (``drafts_for``); the page is the run's, not the
            draft's, so nothing of it is read.
    """
    page_waits_no_more()


def page_waits_no_more() -> None:
    """The person answered: the run's browser page waits for them no more.

    Only the session this worker HOLDS is told — nothing is opened, started or taken over
    to tell it: where the answer came to another worker, the wait ends by itself, bounded
    as it always was.
    """
    from src.infrastructure.browser.pool import running_browser_pool

    context = runtime_context_if_running()
    pool = running_browser_pool()
    if pool is None or context is None or context.runtime_id is None:
        return
    session = pool.held_session(BrowserScope(context.user_id, context.runtime_id))
    if session is not None:
        session.await_person(0)


async def _still_confirmed(session: BrowserSession, content: dict[str, Any]) -> bool:
    """Whether the act still is the one the card showed.

    A ``form`` is read again (its fingerprint); a ``document`` and a ``send`` need the page the
    card showed, and a ``send`` its control and its values as they were. A ``document`` is
    checked on the wire instead: its permit admits the exact body its card was built from.

    Args:
        session: The discussion's browser session, its locks held.
        content: The draft's content.

    Returns:
        True when replaying it sends what the person confirmed.
    """
    ref = content.get("ref")
    enter = bool(content.get("enter"))
    kind = content.get("kind", "form")
    if kind == "form":
        return await session.form_fingerprint(ref, enter=enter) == content.get("fingerprint")
    if urldefrag((await session.where())[0])[0] != content.get("url"):
        return False
    if kind == "send":
        sent = PostIdentity(
            str(content.get("method") or "").upper(), str(content.get("action") or ""), None, False
        )
        current = await session.reread(ref, enter=enter, held=HeldSend(sent, ()))
        return current.fingerprint == content.get("fingerprint")
    return True


async def _replay(session: BrowserSession, content: dict[str, Any]) -> PageSnapshot | None:
    """The confirmed act, replayed once on the page the card showed; None when that changed.

    It runs as the person's confirmed act: whatever it sends leaves as theirs. An act read on
    the page is checked on the page first. A document the post net held is checked on the
    wire: its permit names the exact body its card was built from, the net holds any other
    document again, and a replay that posts nothing has sent nothing.

    Args:
        session: The discussion's browser session, its locks held.
        content: The draft's content.

    Returns:
        The page after the act, or None when the act no longer is the one confirmed.
    """
    if not await _still_confirmed(session, content):
        return None
    ref = content.get("ref")
    enter = bool(content.get("enter"))
    on_the_wire = content.get("kind", "form") == "document"
    if enter and ref is not None:
        await session.click(ref, confirmed=True)  # the field, focused for its Enter
    if on_the_wire:
        session.posts.permit(
            PostIdentity(
                str(content.get("method") or "").upper(),
                str(content.get("action") or ""),
                content.get("body_digest"),
            )
        )
    snapshot = await (
        session.press_key("Enter", confirmed=True) if enter else session.click(ref, confirmed=True)
    )
    if on_the_wire and session.posts.take_passed() is None:
        return None  # the page posted nothing this time: nothing was sent
    return snapshot


__all__ = [
    "drafts_for",
    "execute_browser_commitment_draft",
    "page_waits_no_more",
    "release_browser_commitment_draft",
]
