"""LIA signs in with a login the person kept: asked by the task, confirmed, typed by the server.

ADR-419 (A2), amending ADR-403. On a site's sign-in page, the browser agent asks LIA to sign in
(``browser_sign_in_tool``) when the person kept a login for that very site in their vault
(``vault/sign_in``). The request rides the session beside the acts it held and the page it
handed (one question per part), and the task hands it up as ONE ``BROWSER_SIGN_IN`` draft —
« sign in to <site> as <identifier> »: the identifier shown, the password in no draft.

Once confirmed (by the card, or by the person's grant, ADR-418), the executor below re-checks
the page is still the site, opens the login through the vault's one door and signs in on the
session (``infrastructure/browser/sign_in.py``): the server types, no model ever sees the
password. When the login keeps its site's authenticator key and the card said so (A3), the
server also types the code the site asks next, computed at that moment
(``vault/authenticator``).

In a run nobody watches (a routine) nobody answers a card: the sign-in is asked only once a
grant covers the site, read on the draft's very content, and the draft carries that grant's
stamp, confirmed without a card (``standing_stamps``); with none, nothing is asked. The
sign-in obtained is kept like a handed-back page (``site_sessions.keep``) and the site is then
under the person's account. The effect is claimed and settled by the draft gate, never here
(ADR-263); the browsing call goes on by itself (``call_resume``).
"""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, Annotated, Any, NamedTuple
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg, tool

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.core.field_names import FIELD_STANDING_APPROVALS
from src.core.i18n import resolve_language
from src.core.i18n_drafts import get_browser_sign_in_failed_message
from src.domains.agents.authority.standing import standing_approval
from src.domains.agents.browser import site_sessions
from src.domains.agents.constants import AGENT_BROWSER
from src.domains.agents.context.runtime_context import (
    LiaRuntimeContext,
    runtime_context_if_running,
    tool_runtime_context,
)
from src.domains.agents.data_registry.merge import merge_registry_items_into
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.effects.gate import turn_has_nobody_to_ask
from src.domains.agents.orchestration.step_results import drafts_of
from src.domains.agents.tools.browser_commitments import page_waits_no_more
from src.domains.agents.tools.browser_handover_policy import handover_refusal
from src.domains.agents.tools.browser_tool_support import run_page_tool
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.utils.rate_limiting import rate_limit
from src.domains.vault.authenticator import fresh_code
from src.domains.vault.crypto import VaultSealError
from src.domains.vault.sign_in import (
    KeptLogin,
    confirmed_login,
    identifier_of,
    login_for_page,
    opened,
    page_is_site,
)
from src.infrastructure.browser.sign_in import (
    Credentials,
    SignInAsked,
    SignInOutcome,
    SignInRefusal,
    SignInRefused,
)
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.decorators import track_tool_metrics
from src.infrastructure.observability.metrics_agents import (
    agent_tool_duration_seconds,
    agent_tool_invocations,
)

if TYPE_CHECKING:
    from src.infrastructure.browser.pool import BrowserPool
    from src.infrastructure.browser.session import BrowserSession

__all__ = [
    "browser_sign_in_tool",
    "drafts_for_sign_in",
    "execute_browser_sign_in_draft",
    "release_browser_sign_in_draft",
    "standing_stamps",
]

logger = structlog.get_logger(__name__)

_Runtime = Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg]

#: The tool that hands the draft up: the confirmation queue names it.
_SOURCE_TOOL = "browser_task_tool"


class _Told(NamedTuple):
    """What the agent is told where a page can be handed to the person, and where none can.

    The takeover is named only where it is bound (``browser_handover_policy``, ADR-284).
    """

    offered: str
    withheld: str

    def said(self, handover_offered: bool) -> str:
        """The words for this run.

        Args:
            handover_offered: Whether ``browser_request_takeover_tool`` is bound in this run.

        Returns:
            The sentence the agent reads.
        """
        return self.offered if handover_offered else self.withheld


#: Told to the agent (technical English, ADR-256).
_NO_LOGIN = _Told(
    offered=(
        "No login is kept for this site in the person's vault. Hand the page to them for the "
        "sign-in (browser_request_takeover_tool, reason sign_in), or report that this step "
        "needs them."
    ),
    withheld=(
        "No login is kept for this site in the person's vault, and nobody can take the page in "
        "this run: report that this step needs them."
    ),
)
_UNREADABLE = _Told(
    offered=(
        "The login kept for this site can no longer be opened (the person must type it again "
        "in their vault). Hand the page to them for the sign-in, or report that this step "
        "needs them."
    ),
    withheld=(
        "The login kept for this site can no longer be opened (the person must type it again "
        "in their vault): report that this step needs them."
    ),
)
_NOBODY = (
    "Not performed: signing in types the person's password, this run has nobody to confirm "
    "it, and no standing authorization of theirs covers this site. Nothing was typed. Report "
    "that this step needs the person."
)
_NO_SIGN_IN_FORM = _Told(
    offered=(
        "This page shows no sign-in form LIA could fill, and nothing was asked of the person. "
        "Open the site's own sign-in (its link or button to sign in) and call this tool again "
        "there; on a sign-in page where it still finds none, hand the page to the person for "
        "the sign-in (browser_request_takeover_tool, reason sign_in)."
    ),
    withheld=(
        "This page shows no sign-in form LIA could fill, and nothing was asked of the person. "
        "Open the site's own sign-in (its link or button to sign in) and call this tool again "
        "there; on a sign-in page where it still finds none, report that this step needs the "
        "person."
    ),
)
_FORM_ELSEWHERE = _Told(
    offered=(
        "This sign-in form is not the kept site's, or it sends elsewhere: LIA types a kept "
        "login only on the site it was kept for, and nothing was asked of the person. Hand the "
        "page to them for the sign-in (browser_request_takeover_tool, reason sign_in), or "
        "report that this step needs them."
    ),
    withheld=(
        "This sign-in form is not the kept site's, or it sends elsewhere: LIA types a kept "
        "login only on the site it was kept for, and nothing was asked of the person: report "
        "that this step needs them."
    ),
)
_ALREADY_WAITING = (
    "An act you prepared already awaits the person's confirmation, or the page is handed to "
    "them: the page stays as it is. End your turn now with your report."
)


async def _asked_for(user_id: UUID, url: str) -> SignInAsked | _Told:
    """The sign-in a page may be asked for, or what the agent is told when it may not."""
    async with get_db_context() as db:
        row = await login_for_page(db, user_id, url)
        if row is None:
            return _NO_LOGIN
        try:
            identifier = identifier_of(row)
        except VaultSealError:
            return _UNREADABLE
        return SignInAsked(
            site=row.site,
            login_id=str(row.id),
            identifier=identifier,
            authenticator=row.authenticator_sealed is not None,
        )


async def _page_refusal(
    session: BrowserSession, site: str, *, handover_offered: bool
) -> UnifiedToolOutput | None:
    """What the agent is told when this page could not take the sign-in; None when it could.

    The act's own reading, before any card: the person is never asked to confirm a sign-in the
    act would then refuse (measured on dev, 2026-12-11: a booking grid offering only a link to
    sign in, where the agent stopped instead of opening it).
    """
    refusal = await session.sign_in_refusal(lambda url: page_is_site(url, site))
    if refusal is None:
        return None
    told = _FORM_ELSEWHERE if refusal is SignInRefusal.ELSEWHERE else _NO_SIGN_IN_FORM
    return UnifiedToolOutput.failure(
        message=told.said(handover_offered), error_code=ToolErrorCode.NOT_FOUND
    )


def _draft_content(asked: SignInAsked) -> dict[str, Any]:
    """What the sign-in's draft carries, and what a grant is read against: no secret.

    ``authenticator`` says whether the card announces the code too (A3): only then is one
    typed.
    """
    return {
        "site": asked.site,
        "identifier": asked.identifier,
        "login_id": asked.login_id,
        "authenticator": asked.authenticator,
    }


async def _standing_act(user_id: UUID, asked: SignInAsked) -> str | None:
    """The act whose standing grant answers this sign-in now, or None (ADR-418).

    Read on the very content the draft will carry, so the stamp vouches for what the card
    would have shown.
    """
    approval = await standing_approval(
        user_id, DraftType.BROWSER_SIGN_IN.value, _draft_content(asked)
    )
    return approval.act.value if approval is not None else None


def standing_stamps(asked: SignInAsked | None, drafts: list[dict[str, Any]]) -> dict[str, Any]:
    """The stamp a routine's sign-in carries to the dispatch node, when a grant answered it.

    The dispatch node confirms a stamped draft without a card, in a run nobody watches alone
    (``nodes/draft_standing.answer_by_standing``), through the field the effect gate writes
    for a routine's draft tool (``effects/standing_unattended``).

    Args:
        asked: The sign-in the task asked for, None when it asked none.
        drafts: The drafts it hands up for it.

    Returns:
        The metadata field to add to the task's output; empty when the person answers.
    """
    if asked is None or asked.standing is None:
        return {}
    return {FIELD_STANDING_APPROVALS: {str(draft["draft_id"]): asked.standing for draft in drafts}}


@tool
@track_tool_metrics(
    tool_name="browser_sign_in",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_sign_in_tool(runtime: _Runtime = None) -> UnifiedToolOutput:
    """Sign in to the current page's site with the login the person kept in their vault.

    Use it on a site's sign-in page; when the task needs the person's account, open it first
    (the site's own link or button to sign in): only this tool knows whether a login is kept.
    LIA itself types the identifier and the password once the person confirmed it from a card:
    you never see nor type the password. On a page with no sign-in form it asks nothing and
    says so. When no login is kept for this site, hand the page to the person instead. Act on
    the page no more after it and end your turn with your report: the task pauses, and goes on
    by itself once signed in.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        page = session.page
        if page is None:
            return UnifiedToolOutput.failure(
                message="No page is open.", error_code=ToolErrorCode.INVALID_INPUT
            )
        if session.commitments or session.handed_over is not None:
            return UnifiedToolOutput.failure(
                message=_ALREADY_WAITING, error_code=ToolErrorCode.CONFLICT
            )
        if session.sign_in_asked is not None:
            return UnifiedToolOutput.data_success(
                message="Already asked: act on the page no more, and end your turn now."
            )
        offered = handover_refusal(tool_runtime_context(runtime)) is None
        asked = await _asked_for(session.scope.owner_id, page.url)
        if isinstance(asked, _Told):
            return UnifiedToolOutput.failure(
                message=asked.said(offered), error_code=ToolErrorCode.NOT_FOUND
            )
        refused = await _page_refusal(session, asked.site, handover_offered=offered)
        if refused is not None:
            return refused
        if turn_has_nobody_to_ask():
            # Nobody answers a card in a routine: only a grant may stand in for the person.
            granted = await _standing_act(session.scope.owner_id, asked)
            if granted is None:
                return UnifiedToolOutput.failure(
                    message=_NOBODY, error_code=ToolErrorCode.CAPABILITY_DISABLED
                )
            asked = replace(asked, standing=granted)
        session.sign_in_asked = asked
        when = "under their standing authorization" if asked.standing else "once they confirm it"
        return UnifiedToolOutput.data_success(
            message=f"LIA signs in to {asked.site} with the login the person kept, {when}: act "
            "on the page no more, and end your turn now with a short report of what is done so "
            "far and what remains. The task goes on by itself once signed in."
        )

    return await run_page_tool(runtime, "browser_sign_in", act, "INVALID_INPUT")


def drafts_for_sign_in(
    asked: SignInAsked, language: str | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The draft of the sign-in the task asked for, with the registry items its card reads.

    Args:
        asked: What the task asked: the site, the login, the identifier the card shows.
        language: The language of the card.

    Returns:
        The draft for ``pending_drafts`` — no password in it — and its registry items.
    """
    from src.domains.agents.drafts.service import DraftService

    output = DraftService().create_draft(
        draft_type=DraftType.BROWSER_SIGN_IN,
        content=_draft_content(asked),
        source_tool=_SOURCE_TOOL,
        user_language=language,
    )
    registry: dict[str, Any] = {}
    merge_registry_items_into(registry, output.registry_updates)
    return drafts_of(output, _SOURCE_TOOL, None), registry


async def _login_at_the_act(
    session: BrowserSession, user_id: UUID, content: dict[str, Any], site: str
) -> KeptLogin | str:
    """The login the card named, opened, when everything it showed still holds; else why not.

    Returns:
        The opened login, or the reason nothing will be typed: ``disabled`` (the vault switched
        off), ``stale`` (the page left the site, the login deleted or replaced), ``unreadable``.
    """
    if not settings.vault_enabled:
        return "disabled"
    page = session.page
    if page is None or not site or not page_is_site(page.url, site):
        return "stale"
    async with get_db_context() as db:
        row = await confirmed_login(db, user_id, str(content.get("login_id") or ""), site)
    if row is None:
        return "stale"
    try:
        return opened(row)
    except VaultSealError:
        return "unreadable"


def _credentials(login: KeptLogin, content: dict[str, Any]) -> Credentials:
    """What is typed: a code too only when the card announced it and the key opens (A3)."""
    key = login.authenticator if content.get("authenticator") is True else None
    return Credentials(
        username=login.username,
        password=login.password.get_secret_value(),
        code=None if key is None else partial(fresh_code, key.get_secret_value()),
    )


async def _keep_signed_in(session: BrowserSession, user_id: UUID) -> None:
    """The site is now under the person's account, and the sign-in kept for later visits."""
    url = session.page.url if session.page is not None else ""
    await session.grant_account(url)
    try:
        await site_sessions.keep(user_id, session.context, url)
    except Exception as exc:
        # The sign-in stands in this session; only its keeping for later visits is lost.
        logger.warning("browser_sign_in_not_kept", error_type=type(exc).__name__)


async def _sign_in(session: BrowserSession, user_id: UUID, content: dict[str, Any]) -> str:
    """Sign in on the session's page with the draft's login; the outcome, or why not.

    Returns:
        A ``SignInOutcome`` value when the form was sent, else the reason nothing was typed.
    """
    site = str(content.get("site") or "")
    login = await _login_at_the_act(session, user_id, content, site)
    if isinstance(login, str):
        return login
    try:
        outcome = await session.sign_in_with(
            _credentials(login, content), lambda url: page_is_site(url, site)
        )
    except SignInRefused as refused:
        return refused.reason.value
    await _keep_signed_in(session, user_id)
    return outcome.value


async def execute_browser_sign_in_draft(
    draft_content: dict[str, Any], user_id: Any, deps: Any
) -> dict[str, Any]:
    """Sign in with the confirmed login, on the page the task stood on, once.

    Args:
        draft_content: The draft (``drafts_for_sign_in``): the site, the login, the identifier.
        user_id: The acting person (whose vault, and whose sign-in is kept).
        deps: Unused: the browser is reached through its pool.

    Returns:
        The executors' dict: ``success`` with the site and the outcome (``submitted``, or
        ``uncertain`` when the site still asks for a password), or the error said.
    """
    from src.infrastructure.browser.pool import get_browser_pool

    language = resolve_language()
    context = runtime_context_if_running()
    if context is None or context.runtime_id is None:
        return {"success": False, "error": get_browser_sign_in_failed_message("stale", language)}
    pool = await get_browser_pool()
    session = await pool.acquire_session(
        BrowserScope(context.user_id, context.runtime_id), language, context.timezone
    )
    async with session.task_lock, session.action_lock:
        try:
            result = await _sign_in(session, UUID(str(user_id)), draft_content)
        except Exception as exc:
            # Before the Enter nothing left (the act says « uncertain » from it on).
            logger.warning("browser_sign_in_failed", error_type=type(exc).__name__)
            result = "failed"
        finally:
            session.await_person(0)  # answered: the page need wait no more
    if result not in {outcome.value for outcome in SignInOutcome}:
        logger.info("browser_sign_in_not_made", reason=result)
        return {"success": False, "error": get_browser_sign_in_failed_message(result, language)}
    logger.info("browser_sign_in_made", outcome=result)
    return {"success": True, "site": str(draft_content.get("site") or ""), "outcome": result}


async def release_browser_sign_in_draft(draft_content: dict[str, Any]) -> None:
    """The person declined the sign-in: the page it stood on waits for them no more.

    Args:
        draft_content: The refused draft; nothing of it is read.
    """
    page_waits_no_more()
