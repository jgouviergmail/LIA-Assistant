"""What every browser tool shares: the session, the screenshot, the failure said, the view.

The browser agent's tools (``browser_page_tools.py``) and the planner-facing task
(``browser_tools.py``) read the conversation's session, publish a progressive screenshot,
say a failure in owned words, and render a page view for the model through these helpers.

Phase: evolution F7 — Browser Control (Playwright)
Reference: docs/technical/BROWSER_CONTROL.md
"""

from __future__ import annotations

import base64
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import structlog
from langchain.tools import ToolRuntime
from pydantic import BaseModel, Field

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.core.i18n import resolve_language
from src.domains.agents.constants import AGENT_BROWSER, CONTEXT_DOMAIN_BROWSERS
from src.domains.agents.context.registry import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.context.runtime_context import (
    LiaRuntimeContext,
    tool_runtime_context,
    tool_user_id_str,
)
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
    generate_registry_id,
)
from src.domains.agents.effects.gate import turn_has_nobody_to_ask
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.agents.utils.content_wrapper import wrap_external_content
from src.infrastructure.browser.commitments import Commitment, CommitmentHeld
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.models import PageSnapshot
from src.infrastructure.observability.metrics_browser import browser_acts_held_total

logger = structlog.get_logger(__name__)

if TYPE_CHECKING:
    from src.infrastructure.browser.pool import BrowserPool
    from src.infrastructure.browser.session import BrowserSession
    from src.infrastructure.browser.stakes import Stake


async def emit_progressive_screenshot(
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None,
    session: Any,
    url: str = "",
    title: str = "",
) -> None:
    """Emit a progressive screenshot to the SSE side-channel queue.

    Non-blocking, fire-and-forget. Never raises — failures are silently logged.
    Respects debounce interval to prevent flooding during rapid action sequences.

    Args:
        runtime: Tool runtime for accessing configurable queue.
        session: Browser session with screenshot_with_thumbnail() method.
        url: Current page URL (for frontend display).
        title: Current page title (for frontend display).
    """
    if not settings.browser_progressive_screenshots:
        return

    try:
        _ctx = tool_runtime_context(runtime)
        queue = _ctx.side_channel_queue if _ctx is not None else None
        if queue is None:
            return

        # The timer belongs to the browser context, so another runtime starts fresh.
        user_id = tool_user_id_str(runtime, "unknown")
        now = time.monotonic()
        if now - session.last_screenshot_at < settings.browser_screenshot_debounce_seconds:
            return
        session.last_screenshot_at = now

        # Capture full-res + thumbnail in single Playwright call
        full_res_bytes, thumbnail_bytes = await session.screenshot_with_thumbnail()
        if thumbnail_bytes is None:
            return

        # SSE overlay: send lightweight thumbnail
        image_b64 = base64.b64encode(thumbnail_bytes).decode("ascii")

        from src.domains.agents.api.schemas import ChatStreamChunk

        queue.put_nowait(
            ChatStreamChunk(
                type="browser_screenshot",
                content={
                    "image_base64": image_b64,
                    "url": url,
                    "title": title,
                },
                metadata=None,
            ),
        )

        # A synthetic child keeps its parent's explicit delivery runtime.
        runtime_id = _ctx.delivery_runtime_id if _ctx is not None else None
        if runtime_id and full_res_bytes:
            from src.domains.agents.tools.browser_screenshot_store import (
                store_last_browser_screenshot,
            )

            store_last_browser_screenshot(runtime_id, full_res_bytes)

        logger.debug(
            "browser_progressive_screenshot_emitted",
            user_id=user_id,
            url=url[:100],
            thumbnail_kb=len(thumbnail_bytes) // 1024,
            full_res_kb=len(full_res_bytes) // 1024 if full_res_bytes else 0,
        )
    except Exception as e:
        logger.debug("browser_progressive_screenshot_failed", error=str(e))


def browser_failure(
    error: Exception, event: str, value_error_code: str = "CONFIGURATION_ERROR"
) -> UnifiedToolOutput:
    """Publish owned words and facts; page/transport diagnostics stay at DEBUG."""
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    if isinstance(error, BrowserRefusal):
        code, message = error.reason.code, error.reason.message
    elif isinstance(error, (TimeoutError, PlaywrightTimeoutError)):
        code = "TIMEOUT"
        message = "Browser operation timed out. Check the current page before repeating an action."
    else:
        code = value_error_code if isinstance(error, ValueError) else "EXTERNAL_API_ERROR"
        message = "Browser operation failed. Check the current page before repeating an action."

    log = logger.warning if isinstance(error, ValueError) else logger.error
    log(event, error_type=type(error).__name__, error_code=code)
    logger.debug("browser_error_detail", error=str(error))
    return UnifiedToolOutput.failure(message=message, error_code=code)


# ============================================================================
# DATA REGISTRY INTEGRATION
# ============================================================================


class BrowserPageItem(BaseModel):
    """Schema for browser page data in context registry."""

    url: str = Field(..., description="Page URL.")
    title: str = Field(..., description="Page title.")
    interactive_count: int = Field(default=0, description="Number of interactive elements.")
    content_summary: str = Field(default="", description="Brief content summary.")


ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_BROWSERS,
        agent_name=AGENT_BROWSER,
        item_schema=BrowserPageItem,
        primary_id_field="url",
        display_name_field="title",
        reference_fields=["title", "url"],
        icon="🌐",
    )
)


async def get_browser_session(
    runtime: ToolRuntime[LiaRuntimeContext, Any], user_id: str
) -> tuple[BrowserPool, BrowserSession]:
    """Get the browser session of the declared root runtime, shared with child agents.

    Extracts user language/timezone from runtime config for browser locale.

    Args:
        runtime: The tool runtime (for user preferences).
        user_id: The user ID from validated runtime config.

    Returns:
        Tuple of (pool, session) or raises ValueError.

    Raises:
        ValueError: If the pool is unhealthy or the session limit is reached.
    """
    from src.infrastructure.browser.pool import get_browser_pool

    _ctx = tool_runtime_context(runtime)
    if _ctx is None or _ctx.runtime_id is None or str(_ctx.user_id) != user_id:
        raise BrowserRefusal(BrowserRefusalReason.SCOPE_UNAVAILABLE)
    pool = await get_browser_pool()
    session = await pool.acquire_session(
        BrowserScope(_ctx.user_id, _ctx.runtime_id), resolve_language(_ctx.language), _ctx.timezone
    )
    return pool, session


def make_registry_item(url: str, title: str, interactive_count: int, content: str = "") -> dict:
    """Create a registry update dict for a browser page snapshot.

    Follows the web_fetch pattern: {item_id: RegistryItem}.
    The content (the page view) is included in the payload so that
    generate_data_for_filtering() can serialize it for the response LLM.

    Args:
        url: Page URL.
        title: Page title.
        interactive_count: Number of interactive elements.
        content: The page view (for LLM consumption via data_for_filtering).

    Returns:
        Registry updates dict for UnifiedToolOutput.
    """
    item_id = generate_registry_id(RegistryItemType.BROWSER_PAGE, url)
    registry_item = RegistryItem(
        id=item_id,
        type=RegistryItemType.BROWSER_PAGE,
        payload=BrowserPageItem(
            url=url,
            title=title,
            interactive_count=interactive_count,
            content_summary=content,
        ).model_dump(),
        meta=RegistryItemMeta(
            source="browser_agent",
            domain="browsers",
            timestamp=datetime.now(UTC),
            tool_name="browser_navigate",
        ),
    )
    return {item_id: registry_item}


def view_output(snapshot: PageSnapshot, headline: str) -> UnifiedToolOutput:
    """A page view as the browser agent's model reads it: header, wrapped view, stated cut.

    It enters no registry: inside the agent's loop nobody collects one, and the task's own
    result (``browser_tools.py``) records the page the person sees.

    Args:
        snapshot: The view the session built.
        headline: What happened, first line of the result.

    Returns:
        The tool result; the cut, when the budget made one, is stated after the view.
    """
    if snapshot.dialog_kind is not None:
        message = wrap_external_content(
            snapshot.dialog_message or "", snapshot.url, source_type="browser_page"
        )
        return UnifiedToolOutput.data_success(
            message=(
                f"{headline}\n\nSource: {snapshot.url}\nA {snapshot.dialog_kind} dialog the "
                "page opened blocks it until answered. Its message:\n\n"
                f"{message}\n\nAnswer it with browser_handle_dialog_tool(accept=true or false)."
            ),
            structured_data={
                "url": snapshot.url,
                "title": snapshot.title,
                "dialog_kind": snapshot.dialog_kind,
            },
        )
    if snapshot.changes_only and not snapshot.content:
        wrapped = "(Nothing changed on the page since your last view of it.)"
    else:
        wrapped = wrap_external_content(snapshot.content, snapshot.url, source_type="browser_page")
    if snapshot.changes_only:
        wrapped = (
            "Changes since your last view of this page (+ added, - removed; every other line "
            "and reference is as you saw it):\n\n" + wrapped
        )
    status = (
        f"HTTP status: {snapshot.status} (the site answered this page with an error)\n"
        if snapshot.status is not None
        else ""
    )
    tabs = (
        f"Tab {snapshot.tab_index} of {snapshot.tab_count} open (browser_tabs_tool lists them)\n"
        if snapshot.tab_count > 1
        else ""
    )
    cut = (
        f"\n\n[View cut at its token budget: {snapshot.hidden_lines} more lines. "
        "browser_find_tool locates an element by its words; browser_snapshot_tool with "
        "target=<ref> shows one region whole.]"
        if snapshot.hidden_lines
        else ""
    )
    return UnifiedToolOutput.data_success(
        message=(
            f"{headline}\n\nSource: {snapshot.url}\n{status}{tabs}"
            f"Interactive elements: {snapshot.interactive_count}\n\n{wrapped}{cut}"
        ),
        structured_data={
            "url": snapshot.url,
            "title": snapshot.title,
            "interactive_count": snapshot.interactive_count,
            "hidden_lines": snapshot.hidden_lines,
            "status": snapshot.status,
        },
    )


#: Why an act waits, as the browser agent is told it (technical English, ADR-256).
_STAKE_WORDS: dict[Stake, str] = {
    "contact": "it carries a way to reach or name the person",
    "account": "it acts under the person's account on this site",
}


def held(session: BrowserSession, ref: str | None, pending: Commitment) -> UnifiedToolOutput:
    """An act that commits is not performed: it waits for the person (ADR-059, decision Q1).

    The session keeps it for the task, which hands it up as a draft when it ends; the agent is
    told plainly, so it neither retries the act nor looks for another way to send it. In a
    run nobody watches (a routine), nothing is kept: no card could be answered, so the act is
    refused, said, and the page stays free for the rest of the task.

    Args:
        session: The session the act would have run in.
        ref: The control's reference, None for Enter in the focused field.
        pending: What the act commits.

    Returns:
        The tool's result for the agent.
    """
    why = " and ".join(_STAKE_WORDS[stake] for stake in pending.reasons)
    stake = "+".join(pending.reasons)
    if turn_has_nobody_to_ask():
        browser_acts_held_total.labels(stake=stake, outcome="refused_unattended").inc()
        return UnifiedToolOutput.action_success(
            message=(
                f"Not performed: this would send data ({pending.method.upper()}) in the "
                f"person's name — {why} — and this run has nobody to confirm it. Nothing was "
                "sent and nothing is waiting. Do not look for another way to send it: go on "
                "with what the task asks that needs no such act, and report that this step "
                "needs the person."
            ),
            structured_data={"held_for_confirmation": False, "url": pending.url},
        )
    if all(kept.fingerprint != pending.fingerprint for _ref, kept in session.commitments):
        session.commitments.append((ref, pending))  # a retried act is still ONE card
        browser_acts_held_total.labels(stake=stake, outcome="asked").inc()
    return UnifiedToolOutput.action_success(
        message=(
            f"Not performed: this would send data ({pending.method.upper()}) in the person's "
            f"name — {why} — which they must confirm themselves. It is held for their "
            "confirmation, asked when the task ends, and the page stays as it is until they "
            "answer: act on it no more. Report what you found and that this step awaits the "
            "person's confirmation."
        ),
        structured_data={"held_for_confirmation": True, "url": pending.url},
    )


async def run_page_tool(
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None,
    name: str,
    act: Callable[[BrowserPool, BrowserSession], Awaitable[UnifiedToolOutput]],
    failure_code: str = "CONFIGURATION_ERROR",
) -> UnifiedToolOutput:
    """The frame every page tool shares: the runtime checked, the session read, a failure said.

    Args:
        runtime: The tool's runtime.
        name: The tool's name, without its ``_tool`` suffix.
        act: What the tool does with the pool and the session.
        failure_code: The code an unforeseen ``ValueError`` carries.

    Returns:
        What ``act`` returned, or the failure said in owned words (never raised).
    """
    config = validate_runtime_config(runtime, name)
    if isinstance(config, UnifiedToolOutput):
        return config
    try:
        pool, session = await get_browser_session(runtime, str(config.user_id))
        # Calls a model makes side by side drive ONE page: they act one after the other,
        # each reading the view the previous one left (ADR-059).
        async with session.action_lock:
            if session.lost:
                # The task's lease was lost to another owner: no later effect (ADR-059).
                raise BrowserRefusal(BrowserRefusalReason.SESSION_MOVED)
            try:
                return await act(pool, session)
            except CommitmentHeld as hold:
                # The post net stopped a form the act posted: it waits for the person too.
                return held(session, hold.ref, hold.commitment)
    except Exception as error:
        return browser_failure(error, f"{name}_error", failure_code)


async def shown(
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None,
    session: BrowserSession,
    snapshot: PageSnapshot,
    headline: str,
    *,
    pool: BrowserPool | None = None,
) -> UnifiedToolOutput:
    """A page view after an action: Redis told of a navigation, the screenshot sent, the view.

    Args:
        runtime: The tool's runtime (its side channel takes the screenshot).
        session: The session the action ran in.
        snapshot: The view the session built.
        headline: What happened.
        pool: Given after a navigation: the page is recorded for cross-worker recovery.

    Returns:
        The tool result.
    """
    if pool is not None:
        await pool.update_session_redis(session.scope, snapshot.url, snapshot.title)
    await emit_progressive_screenshot(runtime, session, snapshot.url, snapshot.title)
    return view_output(snapshot, headline)
