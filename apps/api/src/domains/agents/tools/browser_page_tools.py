"""The browser agent's tools: observe a page and act on it by reference.

Bound by ``browser_task_tool`` to the browser agent's ReAct loop, never offered to the
planner. Every tool reads the conversation's session through ``run_page_tool`` (runtime
checked, failure said in owned words) and answers with the page's view (``shown``):
the agent acts on the element each reference names (``infrastructure/browser/page_view``).

Phase: evolution F7 — Browser Control (Playwright)
Reference: docs/technical/BROWSER_CONTROL.md
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any, Literal

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg, tool
from pydantic import BaseModel, Field

from src.core.config import settings
from src.core.constants import BROWSER_FIND_DEFAULT_RESULTS, BROWSER_FIND_MAX_RESULTS
from src.domains.agents.api.run_origin import chat_cards_reach_the_person
from src.domains.agents.browser import site_sessions
from src.domains.agents.browser.takeover import TakeoverReason, open_request
from src.domains.agents.constants import AGENT_BROWSER
from src.domains.agents.context.runtime_context import LiaRuntimeContext, tool_runtime_context
from src.domains.agents.tools.browser_sign_in import browser_sign_in_tool
from src.domains.agents.tools.browser_tool_support import held, run_page_tool, shown
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.lookup_parameters import bounded_count
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.text_window import (
    read_window_budget,
    window_fields,
    window_message,
    window_of,
)
from src.domains.agents.utils.content_wrapper import wrap_external_content
from src.domains.agents.utils.rate_limiting import rate_limit
from src.infrastructure.observability.decorators import track_tool_metrics
from src.infrastructure.observability.metrics_agents import (
    agent_tool_duration_seconds,
    agent_tool_invocations,
)

if TYPE_CHECKING:
    from src.infrastructure.browser.pool import BrowserPool
    from src.infrastructure.browser.session import BrowserSession

#: The injected runtime: a plain alias, so LangChain still reads its InjectedToolArg marker.
_Runtime = Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg]

logger = structlog.get_logger(__name__)

_REF_DESCRIPTION = (
    "Element reference exactly as the latest view writes it after 'ref=' (e.g. 'e12', 'f1e3')"
)
_FIND_MAX_RESULTS_DESCRIPTION = (
    f"Most matches to return, 1 to {BROWSER_FIND_MAX_RESULTS} "
    f"(default {BROWSER_FIND_DEFAULT_RESULTS}). The total is always counted."
)


@tool
@track_tool_metrics(
    tool_name="browser_navigate",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_navigate_tool(
    url: Annotated[str, "The URL to navigate to"],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Open a URL and return the page's view: every control with the reference to act on it.

    The view folds long lists and may be cut at its budget; both are stated, with the way
    to see the rest.
    """
    # Web Risk screening (lot D, 2026-08): a flagged URL is never opened.
    # Fail-open inside the gate — screening unavailability never blocks.
    from src.domains.agents.tools.url_screening import web_risk_gate

    blocked_output = await web_risk_gate(url, runtime)
    if blocked_output is not None:
        return blocked_output

    async def act(pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        await _restore_kept_sign_in(session, url)
        snapshot = await session.navigate(url)
        return await shown(runtime, session, snapshot, f"**{snapshot.title}**", pool=pool)

    return await run_page_tool(runtime, "browser_navigate", act)


@tool
@track_tool_metrics(
    tool_name="browser_snapshot",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_snapshot_tool(
    target: Annotated[
        str | None,
        "Reference of one element to show whole (a folded list, a region, a menu), its "
        "links with their addresses; omit for the page's view",
    ] = None,
    depth: Annotated[
        int | None, "Levels below the page or the target to show, 1 or more; omit for all"
    ] = None,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Observe the current page again, or unfold one element of it whole.

    Use it when the page changed by itself (a loading result, a timer), to unfold what a view
    folded, or to read the addresses of a region's links.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.snapshot(
            target=target, depth=None if depth is None else max(1, depth)
        )
        where = f"**{snapshot.title}**" if target is None else f"{target} on **{snapshot.title}**"
        return await shown(runtime, session, snapshot, where)

    return await run_page_tool(runtime, "browser_snapshot", act)


@tool
@track_tool_metrics(
    tool_name="browser_find",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_find_tool(
    text: Annotated[str, "Words to look for on the page, case ignored: a label, a name, a price"],
    max_results: Annotated[int | None, _FIND_MAX_RESULTS_DESCRIPTION] = None,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Find elements and texts anywhere on the current page, folded or cut ones included.

    Each match carries the reference to act on: a text names the element around it, a link
    its address.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        limit = bounded_count(
            BROWSER_FIND_DEFAULT_RESULTS if max_results is None else max_results,
            BROWSER_FIND_MAX_RESULTS,
        )
        found = await session.find(text, limit)
        shown_count = len(found.matches)
        listed = "\n".join(found.matches) if found.matches else "(no match)"
        wrapped = wrap_external_content(listed, found.url, source_type="browser_page")
        more = f"; the first {shown_count} shown" if shown_count < found.total else ""
        return UnifiedToolOutput.data_success(
            message=(
                f"{found.total} match(es) on **{found.title}**{more}\n\n"
                f"Source: {found.url}\n\n{wrapped}"
            ),
            structured_data={
                "url": found.url,
                "title": found.title,
                "total": found.total,
                "shown": shown_count,
            },
        )

    return await run_page_tool(runtime, "browser_find", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_read_text",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_read_text_tool(
    target: Annotated[
        str | None, "Reference of one element whose text to read; omit for the page's main content"
    ] = None,
    offset: Annotated[
        int, "Character to read from: 0 first, then the next offset the previous reading named"
    ] = 0,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Read the text of the current page, or of one element, whole, window by window.

    Use it to read an article, a description or a table in full; each window says where the
    next one starts.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        page_text = await session.read_text(target)
        window = window_of(page_text.content, offset, read_window_budget())
        wrapped = wrap_external_content(window.content, page_text.url, source_type="browser_page")
        return UnifiedToolOutput.data_success(
            message=(
                f"{window_message(page_text.title, window)}\n\n"
                f"Source: {page_text.url}\n\n{wrapped}"
            ),
            structured_data={
                "url": page_text.url,
                "title": page_text.title,
                **window_fields(window),
            },
        )

    return await run_page_tool(runtime, "browser_read_text", act)


@tool
@track_tool_metrics(
    tool_name="browser_click",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_click_tool(
    ref: Annotated[str, _REF_DESCRIPTION],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Click the element a reference names; returns the page's view after the click."""

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        pending = await session.commitment(ref, enter=False)
        if pending is not None:
            return held(session, ref, pending)
        snapshot = await session.click(ref)
        return await shown(runtime, session, snapshot, f"Clicked {ref} on **{snapshot.title}**")

    return await run_page_tool(runtime, "browser_click", act)


@tool
@track_tool_metrics(
    tool_name="browser_fill",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_fill_tool(
    ref: Annotated[str, _REF_DESCRIPTION],
    value: Annotated[str, "The value to fill into the form field"],
    slowly: Annotated[
        bool, "Type key by key, for a field that suggests as you type (autocomplete)"
    ] = False,
    submit: Annotated[bool, "Press Enter once the value is typed"] = False,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Fill the form field a reference names; returns the page's view after the input.

    Values are sanitized (control characters removed, length bounded). A secret field
    (password, card, one-time code) is refused.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.fill(ref, value, slowly=slowly)
        if submit:
            pending = await session.commitment(ref, enter=True)
            if pending is not None:
                return held(session, ref, pending)
            snapshot = await session.press_key("Enter")
        return await shown(runtime, session, snapshot, f"Filled {ref} on **{snapshot.title}**")

    return await run_page_tool(runtime, "browser_fill", act, "INVALID_INPUT")


class BrowserFormField(BaseModel):
    """One field of a form to fill."""

    ref: str = Field(..., description=_REF_DESCRIPTION)
    value: str = Field(
        ...,
        description="Text to type; for a list, the label of its option; for a box, true or false",
    )


@tool
@track_tool_metrics(
    tool_name="browser_fill_form",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_fill_form_tool(
    fields: Annotated[list[BrowserFormField], "Every field to fill, in the form's order"],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Fill several fields of a form in one action: text, lists and boxes; returns the view after.

    Every field is checked first: a secret field or a missing reference refuses the whole form.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.fill_form([(field.ref, field.value) for field in fields])
        headline = f"Filled {len(fields)} field(s) on **{snapshot.title}**"
        return await shown(runtime, session, snapshot, headline)

    return await run_page_tool(runtime, "browser_fill_form", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_select_option",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_select_option_tool(
    ref: Annotated[str, _REF_DESCRIPTION],
    options: Annotated[list[str], "Labels of the options to choose, as the view lists them"],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Choose options of a list (a combobox whose options the view lists under it)."""

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.select_option(ref, options)
        headline = f"Chose {', '.join(options)} in {ref} on **{snapshot.title}**"
        return await shown(runtime, session, snapshot, headline)

    return await run_page_tool(runtime, "browser_select_option", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_press_key",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_press_key_tool(
    key: Annotated[str, "Keyboard key to press (e.g., 'Enter', 'Tab', 'Escape')"],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Press a keyboard key (Enter, Tab, Escape, Arrow keys, etc.).

    Only whitelisted keys are allowed for security.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        if key.strip().lower() == "enter":
            pending = await session.commitment(None, enter=True)
            if pending is not None:
                return held(session, None, pending)
        snapshot = await session.press_key(key)
        return await shown(runtime, session, snapshot, f"Pressed {key} on **{snapshot.title}**")

    return await run_page_tool(runtime, "browser_press_key", act)


@tool
@track_tool_metrics(
    tool_name="browser_hover",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_hover_tool(
    ref: Annotated[str, _REF_DESCRIPTION],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Rest the pointer on an element, to open a menu or a tooltip that opens on hover."""

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.hover(ref)
        return await shown(runtime, session, snapshot, f"Hovered {ref} on **{snapshot.title}**")

    return await run_page_tool(runtime, "browser_hover", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_drag",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_drag_tool(
    source_ref: Annotated[str, "Reference of the element to drag"],
    target_ref: Annotated[str, "Reference of the element to drop it on"],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Drag one element onto another (a card to a column, a handle along a slider)."""

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.drag(source_ref, target_ref)
        headline = f"Dragged {source_ref} onto {target_ref} on **{snapshot.title}**"
        return await shown(runtime, session, snapshot, headline)

    return await run_page_tool(runtime, "browser_drag", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_wait_for",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_wait_for_tool(
    text: Annotated[str | None, "Wait until this text shows on the page"] = None,
    text_gone: Annotated[str | None, "Wait until this text is gone from the page"] = None,
    seconds: Annotated[float | None, "Wait this many seconds"] = None,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Wait for a result that takes time (a text that shows, a spinner that goes), then observe.

    Every wait is bounded; the result says whether what was awaited happened.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.wait_for(text=text, text_gone=text_gone, seconds=seconds)
        outcome = (
            "The awaited change happened"
            if snapshot.waited_for_met is not False
            else (
                "The awaited change did not happen within "
                f"{settings.browser_page_load_timeout_seconds} s; the view is the page now"
            )
        )
        return await shown(runtime, session, snapshot, f"{outcome} on **{snapshot.title}**")

    return await run_page_tool(runtime, "browser_wait_for", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_navigate_back",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_navigate_back_tool(runtime: _Runtime = None) -> UnifiedToolOutput:
    """Go back to the previous page of the current tab; returns its view."""

    async def act(pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.go_back()
        return await shown(runtime, session, snapshot, f"Back on **{snapshot.title}**", pool=pool)

    return await run_page_tool(runtime, "browser_navigate_back", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_tabs",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_tabs_tool(
    action: Annotated[
        Literal["list", "select", "close"],
        "list: the open tabs; select: make the tab at index current; close: close it",
    ] = "list",
    index: Annotated[int | None, "The tab's index as the list gives it (select, close)"] = None,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """List the open tabs, switch to one, or close one.

    A link or button that opens a new tab moves the agent to it; this tool goes back.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        if action == "list":
            tabs = await session.list_tabs()
            listed = "\n".join(
                f"{tab.index}: {tab.title} — {tab.url}{' (current)' if tab.current else ''}"
                for tab in tabs
            )
            current = next((tab.url for tab in tabs if tab.current), "browser_tabs")
            return UnifiedToolOutput.data_success(
                message=f"{len(tabs)} open tab(s):\n\n"
                + wrap_external_content(listed, current, source_type="browser_page"),
                structured_data={"tabs": [tab.model_dump() for tab in tabs]},
            )
        snapshot = await (
            session.select_tab(index) if action == "select" else session.close_tab(index)
        )
        verb = "Switched to" if action == "select" else "Closed a tab; now on"
        return await shown(runtime, session, snapshot, f"{verb} **{snapshot.title}**")

    return await run_page_tool(runtime, "browser_tabs", act, "INVALID_INPUT")


@tool
@track_tool_metrics(
    tool_name="browser_handle_dialog",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_handle_dialog_tool(
    accept: Annotated[bool, "True to accept the dialog (OK), false to dismiss it (Cancel)"],
    prompt_text: Annotated[
        str | None, "For a prompt dialog accepted: the text it asks for; omit otherwise"
    ] = None,
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Answer the dialog (alert, confirm, prompt) that blocks the page; returns the view after."""

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        snapshot = await session.handle_dialog(accept, prompt_text)
        verb = "Accepted" if accept else "Dismissed"
        return await shown(runtime, session, snapshot, f"{verb} the dialog on **{snapshot.title}**")

    return await run_page_tool(runtime, "browser_handle_dialog", act, "INVALID_INPUT")


#: Told to the agent when no person can take a page in this run (technical English, ADR-256).
_NO_PERSON_IN_THIS_RUN = (
    "No person can take the wheel in this run: stop, and report that this step needs the person."
)
_NO_LIVE_VIEW_WHERE_THEY_WRITE = (
    "The person is writing from a surface that shows no card, hence no live view: a page is "
    "handed over in LIA's web chat only. Stop, and report that this step needs them there "
    "(they ask again from the web chat)."
)


def _nobody_to_hand_the_page_to(context: LiaRuntimeContext | None, page: object) -> str | None:
    """Why no page can be handed over in this run, as the agent is told; None when one can.

    A page is taken from the card of the chat, which opens its live view: a run nobody
    typed has nobody to take it, and a surface that draws no card (a messaging channel) has
    nothing to take it from — the tool refuses there rather than ask for a card nobody sees
    (ADR-327's rule, ``chat_cards_reach_the_person``).
    """
    if (
        not settings.browser_takeover_enabled
        or context is None
        or context.is_automated_source
        or page is None
        or context.delivery_runtime_id is None
    ):
        return _NO_PERSON_IN_THIS_RUN
    if not chat_cards_reach_the_person():
        return _NO_LIVE_VIEW_WHERE_THEY_WRITE
    return None


@tool
@track_tool_metrics(
    tool_name="browser_request_takeover",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_write_calls,
    window_seconds=lambda: settings.browser_rate_limit_write_window,
    scope="user",
)
async def browser_request_takeover_tool(
    reason: Annotated[
        TakeoverReason,
        "Why the person must act: 'sign_in' (a login) or 'human_check' (a CAPTCHA, a bot check)",
    ],
    runtime: _Runtime = None,
) -> UnifiedToolOutput:
    """Hand the page to the person for a sign-in or a human check; then act on it no more.

    The person takes the wheel from a card in the chat: they see the page live and act on it
    with their own hands (nothing they type reaches you). The task pauses meanwhile and goes
    on by itself, from the page as they left it, once they gave it back. For a sign-in, call
    browser_sign_in_tool first: hand the page over only when it answers that no login is kept
    for the site or that it can no longer be opened.
    """

    async def act(_pool: BrowserPool, session: BrowserSession) -> UnifiedToolOutput:
        context = tool_runtime_context(runtime)
        page = session.page
        nobody = _nobody_to_hand_the_page_to(context, page)
        if nobody is not None or page is None:
            return UnifiedToolOutput.failure(
                message=nobody or _NO_PERSON_IN_THIS_RUN,
                error_code=ToolErrorCode.CAPABILITY_DISABLED,
            )
        if session.commitments or session.sign_in_asked is not None:
            # One question per part: the page cannot wait for a confirmation AND be taken.
            return UnifiedToolOutput.failure(
                message="An act you prepared, or LIA's sign-in, already awaits the person's "
                "confirmation: the page stays as it is. End your turn now with your report; "
                "hand the page over afterwards if it still needs the person.",
                error_code=ToolErrorCode.CONFLICT,
            )
        if session.handed_over is not None:
            # Asked again: the page is theirs already, and ONE request waits for them.
            return UnifiedToolOutput.data_success(
                message="Already handed to the person: act on the page no more, and end "
                "your turn now with a short report of what is done so far and what remains."
            )
        request = await open_request(
            user_id=str(session.scope.owner_id),
            runtime_id=str(session.scope.runtime_id),
            url=page.url,
            reason=reason,
        )
        # The task hands the request up as it ends (``browser_task_tool``): its card is the
        # question the turn pauses on, and the page is acted on no more meanwhile.
        session.handed_over = request.takeover_id
        session.await_person(settings.browser_takeover_seconds)
        what = "sign in" if reason == "sign_in" else "pass the human check"
        return UnifiedToolOutput.data_success(
            message=f"Handed to the person on {request.site}: act on the page no more, and "
            "end your turn now with a short report of what is done so far and what remains. "
            f"The task pauses while they {what} themselves; it goes on by itself, from the "
            "page as they left it, once they gave it back.",
            structured_data={"takeover": request.to_card()},
        )

    return await run_page_tool(runtime, "browser_request_takeover", act, "INVALID_INPUT")


async def _restore_kept_sign_in(session: BrowserSession, url: str) -> None:
    """Load the sign-in the person kept for ``url``'s site, if any (ADR-403); fail open.

    Signed in, the context acts under their account on that site (ADR-059 amendment (k)):
    what it sends there that is no read waits for them. A sign-in loaded that could not be
    marked stops the navigation — the browser never acts signed in without knowing it.
    """
    if not settings.browser_takeover_enabled:
        return
    try:
        restored = await site_sessions.restore(session.scope.owner_id, session.context, url)
    except Exception as exc:
        # The task goes on signed out: the site asks again, and the person can take the wheel.
        logger.warning("browser_site_session_restore_failed", error_type=type(exc).__name__)
        return
    if restored:
        await session.grant_account(url)


#: The tools ``browser_task_tool`` binds to the browser agent, in the order its prompt lists them.
BROWSER_PAGE_TOOLS = (
    browser_navigate_tool,
    browser_snapshot_tool,
    browser_find_tool,
    browser_read_text_tool,
    browser_click_tool,
    browser_fill_tool,
    browser_fill_form_tool,
    browser_select_option_tool,
    browser_press_key_tool,
    browser_hover_tool,
    browser_drag_tool,
    browser_wait_for_tool,
    browser_navigate_back_tool,
    browser_tabs_tool,
    browser_handle_dialog_tool,
    browser_sign_in_tool,
    browser_request_takeover_tool,
)

__all__ = [
    "BROWSER_PAGE_TOOLS",
    "BrowserFormField",
    "browser_click_tool",
    "browser_drag_tool",
    "browser_fill_form_tool",
    "browser_fill_tool",
    "browser_find_tool",
    "browser_handle_dialog_tool",
    "browser_hover_tool",
    "browser_navigate_back_tool",
    "browser_navigate_tool",
    "browser_press_key_tool",
    "browser_request_takeover_tool",
    "browser_read_text_tool",
    "browser_select_option_tool",
    "browser_snapshot_tool",
    "browser_tabs_tool",
    "browser_wait_for_tool",
]
