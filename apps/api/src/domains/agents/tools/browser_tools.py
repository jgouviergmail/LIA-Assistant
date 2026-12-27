"""
Browser Control: the planner-facing task.

``browser_task_tool`` takes a natural-language task and runs the browser agent's ReAct loop
over the page tools (``browser_page_tools.py``): navigate, observe, find, read, click, fill,
choose, wait, switch tabs, answer dialogs — autonomously, in the conversation's browser
session. Shared helpers live in ``browser_tool_support.py``.

Design Decision:
    Uses @tool + decorators instead of @connector_tool because:
    - Browser control is a standalone operation (no external OAuth/API key)
    - @connector_tool is designed for Google/external API connectors
    - Simpler pattern: @tool + @track_tool_metrics + @rate_limit
    - Same pattern as web_fetch_tools.py

Security (CRITICAL — multi-tenant):
    - SSRF prevention: the URL the agent asks for, then every request, redirect hop,
      popup and WebSocket through the context's network guard (ADR-059)
    - Input sanitization (fill values, key whitelist); secret fields never typed
    - Content wrapping (prompt injection prevention via wrap_external_content)
    - Session isolation per account and runtime (separate BrowserContext)
    - Global session coordination via Redis (prevents resource exhaustion)

Phase: evolution F7 — Browser Control (Playwright)
Reference: docs/technical/BROWSER_CONTROL.md
"""

from contextlib import suppress
from typing import TYPE_CHECKING, Annotated, Any

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg, tool

from src.core.config import settings
from src.core.i18n import get_language_name, resolve_language
from src.core.llm_config_helper import (
    get_effective_context_window_for_slot,
    get_llm_config_for_agent,
    may_write_its_reasoning,
)
from src.core.run_config import run_id_of
from src.domains.agents.browser.address_provenance import private_addresses
from src.domains.agents.browser.catalogue_manifests import (
    BROWSER_TASK_DESCRIPTION,
    BROWSER_TASK_PARAMETER_DESCRIPTION,
)
from src.domains.agents.browser.takeover import TakeoverRequest, close_request, request_of
from src.domains.agents.constants import AGENT_BROWSER
from src.domains.agents.context.runtime_context import (
    LiaRuntimeContext,
    tool_owner_identity,
    tool_runtime_context,
)
from src.domains.agents.data_registry.merge import merge_registry_items
from src.domains.agents.orchestration.step_results import PENDING_DRAFTS_KEY
from src.domains.agents.prompts.scratchpad import render_scratchpad
from src.domains.agents.tools.browser_commitments import drafts_for
from src.domains.agents.tools.browser_handover import drafts_for_handover
from src.domains.agents.tools.browser_handover_policy import (
    handover_prompt_vars,
    handover_refusal,
)
from src.domains.agents.tools.browser_journey import (
    cut_short,
    journey_end,
    restated,
    task_told,
)
from src.domains.agents.tools.browser_page_tools import page_tools_for
from src.domains.agents.tools.browser_sign_in import drafts_for_sign_in, standing_stamps
from src.domains.agents.tools.browser_tool_support import (
    browser_failure,
    get_browser_session,
    make_registry_item,
)
from src.domains.agents.tools.call_resume import CALL_REPORT_KEY, asking, resume_for
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner_budget import tool_rounds_for
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.agents.utils.content_wrapper import wrap_external_content
from src.domains.agents.utils.rate_limiting import rate_limit
from src.domains.agents.utils.react_budget import tool_result_token_budget
from src.infrastructure.browser.stakes import Owner, region_of_number, region_of_timezone
from src.infrastructure.observability.decorators import track_tool_metrics
from src.infrastructure.observability.metrics_agents import (
    agent_tool_duration_seconds,
    agent_tool_invocations,
)

if TYPE_CHECKING:
    from src.infrastructure.browser.commitments import Commitment
    from src.infrastructure.browser.session import BrowserSession
    from src.infrastructure.browser.sign_in import SignInAsked


def _browser_prompt_vars(
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None,
    current_url: str,
    *,
    handover_offered: bool,
) -> dict[str, str]:
    """What the browser agent's prompt reads: its budget, the person's language, the open page.

    The budget is the loop's own (``tool_rounds_for``), never a number written in the prompt
    (ADR-284); the open page is its address alone, as external data: a title is the site's words.
    Written reasoning is asked for only where the slot's model may be asked (ADR-310, amended).
    A handover is named only where the task binds its tool (``browser_handover_policy``).

    Args:
        runtime: The tool runtime; None outside a run.
        current_url: The address of the open page, empty when none is open.
        handover_offered: Whether ``browser_request_takeover_tool`` is bound in this run.

    Returns:
        One value per placeholder of ``browser_agent_prompt`` but the clock's.
    """
    rounds = tool_rounds_for(settings.browser_react_max_iterations)
    scratchpad = render_scratchpad(
        "browser_agent_prompt",
        written=may_write_its_reasoning(get_llm_config_for_agent(settings, AGENT_BROWSER)),
    )
    context = tool_runtime_context(runtime)
    return {
        "context_instructions": "",
        "browser_tool_rounds": str(rounds),
        "browser_consolidation_round": str(max(1, rounds * 4 // 5)),
        "user_language": get_language_name(
            resolve_language(context.language if context is not None else None)
        ),
        "current_page": (
            wrap_external_content(current_url, current_url, source_type="browser_page")
            if current_url
            else "none (no page is open yet)"
        ),
        "scratchpad_rule": scratchpad.rule,
        "scratchpad_example": scratchpad.example,
        "scratchpad_output": scratchpad.output,
        **handover_prompt_vars(offered=handover_offered),
    }


def _served(
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None, task: str
) -> tuple[Owner, frozenset[str]]:
    """Whom the task serves, and which of its addresses their own records gave (ADR-059 (k)).

    The browser reads it to know what an act carries of the person: their name, where a
    number written their national way is read (their declared number's region, their
    clock's), and where a link from their mail leads. Nothing of it is told to the browser
    agent's model.
    """
    identity = tool_owner_identity(runtime)
    context = tool_runtime_context(runtime)
    regions = (
        region_of_number(identity.phone_number),
        region_of_timezone(context.timezone) if context is not None else None,
    )
    owner = Owner(
        names=(identity.full_name,) if identity.full_name else (),
        regions=tuple(dict.fromkeys(region for region in regions if region)),
    )
    asked = f"{context.user_message} {context.turn_request}" if context is not None else ""
    return owner, private_addresses(task, asked)


def _run_of(runtime: ToolRuntime[LiaRuntimeContext, Any] | None) -> str | None:
    """The run a task belongs to, None when it names none (a run id has one reader)."""
    return (run_id_of(runtime.config) or None) if runtime is not None else None


def _page_awaits_its_answer() -> UnifiedToolOutput:
    """What a task returns when it may not start: the page awaits the person's answer.

    One browsing task that asks per turn (ADR-059 amendment (k), owner decision): before
    the answer its page must stay, and after it no other journey starts — the engines hold
    that second half (``react_call_execution._journey_guard``, ``held_steps.closed_for_the_turn``).
    What it asked is an act it held for their confirmation, or the page it handed to them.

    Returns:
        A failure the calling model reads (technical English): nothing ran, and why.
    """
    return UnifiedToolOutput.failure(
        message=(
            "Not started: a browsing task of this turn waits for the person (an act to "
            "confirm, or the page handed to them), and its page must stay as it is. No "
            "other browsing task starts in this turn. Report that this part was not done; "
            "the person can ask for it in a new message."
        ),
        error_code=ToolErrorCode.CONFLICT.value,
    )


async def _asked(
    session: BrowserSession, answered: bool, run: str | None
) -> tuple[list[tuple[str | None, Commitment]], TakeoverRequest | None, SignInAsked | None]:
    """What the task asks the person as it ends, taken off its session under its lock.

    The acts it held for their confirmation, the page it handed to them, or the sign-in it
    asked LIA to make with a login they kept (one question per part:
    ``browser_request_takeover_tool``, ``browser_sign_in_tool``). Only a task that ANSWERED
    asks: a run that ended without an answer shows no card, so nothing waits for one — a
    handed page's request ends. What is asked keeps the page for the person, bounded, and no
    other task of the run starts on it before they answered; nothing asked, the page waits
    for nobody.

    Args:
        session: The discussion's browser session, the task's lock held.
        answered: Whether the task's sub-loop ended with an answer.
        run: The run the task belongs to, None when it names none.

    Returns:
        The held acts, the handed page's request and the sign-in asked — at most one of them
        not empty.
    """
    held_acts, session.commitments = session.commitments, []
    handed, session.handed_over = session.handed_over, None
    sign_in, session.sign_in_asked = session.sign_in_asked, None
    request = await request_of(handed) if handed is not None and answered else None
    if handed is not None and request is None:
        # Nobody will be shown its card: a ticket opens it no more.
        await close_request(handed)
    if not answered:
        held_acts, sign_in = [], None
    seconds = 0
    if held_acts or sign_in is not None:
        seconds = settings.browser_commitment_hold_seconds
    elif request is not None:
        seconds = settings.browser_takeover_seconds
    session.await_person(seconds, asked_by=run)
    return held_acts, request, sign_in


def _nothing_asked(session: BrowserSession) -> None:
    """A task that ends with no result to show: its page waits for nobody.

    Raised or cancelled, it hands no card up — nobody could ever answer one. The acts it
    held, the page it handed and the sign-in it asked are dropped with it, so the next task
    finds a page nobody holds; a handed page's request ends by its own deadline. Nothing is
    awaited: this runs on the way out of a cancellation too.

    Args:
        session: The discussion's browser session, the task's lock held.
    """
    session.commitments = []
    session.handed_over = None
    session.sign_in_asked = None
    session.await_person(0)


def _answered(
    task: str,
    answer: str,
    page: tuple[str, str],
    partial: dict[str, Any],
    held_acts: list[tuple[str | None, Commitment]],
    handed: TakeoverRequest | None = None,
    sign_in: SignInAsked | None = None,
    *,
    report: str,
    closing: str,
) -> UnifiedToolOutput:
    """The task's answer as the tool returns it, with what it asks the person.

    Args:
        task: The task as it was asked.
        answer: The agent's final message: it quotes pages, so it is wrapped as external.
        page: The address and the title the task ended on.
        partial: What a run its budget closed adds (``partial_fields``).
        held_acts: The acts it held for the person's confirmation: one draft each.
        handed: The request of the page it handed to the person, when it handed one: the
            draft is its card, and the call goes on once they gave the page back (ADR-403).
        sign_in: The sign-in it asked LIA to make with a login the person kept: one draft,
            and the call goes on once it is made (ADR-419); in a run nobody watches, the
            draft carries the stamp of the grant that answered it (ADR-418).
        report: What THIS part of the task answered: with held acts, the call goes on once
            they are decided, and its record keeps each part's own report.
        closing: What follows the answer of a part that went on and holds nothing more
            (``browser_journey.journey_end``): stated after the page's words, as LIA's own.

    Returns:
        The answer, the page it ended on, and the drafts the person confirms one at a time.
    """
    url, title = page
    language = resolve_language()
    stamps: dict[str, Any] = {}
    if handed is not None:
        drafts, draft_items = drafts_for_handover(handed, language)
    elif sign_in is not None:
        drafts, draft_items = drafts_for_sign_in(sign_in, language)
        stamps = standing_stamps(sign_in, drafts)
    else:
        drafts, draft_items = drafts_for(held_acts, language)
    return UnifiedToolOutput.data_success(
        message=(
            wrap_external_content(answer, url or "browser_agent", source_type="browser_page")
            + ("" if drafts else closing)
        ),
        structured_data={
            # The manifest's declared output: what a later step reads as
            # $steps.<id>.content, unwrapped (an e-mail quoting it takes no markers).
            "content": answer,
            "url": url,
            "title": title,
            "task": task,
            **partial,
        },
        registry_updates=merge_registry_items(
            make_registry_item(url or "about:blank", title or "Browser Task", 0, answer),
            draft_items,
        ),
        metadata=(
            {
                "requires_confirmation": True,
                PENDING_DRAFTS_KEY: drafts,
                # The call goes on once they are decided: its record so far (ADR-059 (k)).
                CALL_REPORT_KEY: asking({"task": task}, report),
                **stamps,
            }
            if drafts
            else None
        ),
    )


@tool
@track_tool_metrics(
    tool_name="browser_task",
    agent_name=AGENT_BROWSER,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: settings.browser_rate_limit_read_calls,
    window_seconds=lambda: settings.browser_rate_limit_read_window,
    scope="user",
)
async def browser_task_tool(
    task: Annotated[str, BROWSER_TASK_PARAMETER_DESCRIPTION],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Run a browsing task through the browser agent's own loop.

    The model reads ``BROWSER_TASK_DESCRIPTION`` (set after this function), never this text.

    Args:
        task: The browsing task, as the person asked it.
        runtime: The tool runtime, injected.

    Returns:
        The task's result, the acts it asks the person about, or its failure.
    """
    config = validate_runtime_config(runtime, "browser_task")
    if isinstance(config, UnifiedToolOutput):
        return config
    # Invoked again once the act an earlier part held was confirmed and performed
    # (ADR-059 (k)): it goes on from the page that act led to. An act refused or failed
    # resumes nothing — the engine says so itself, and no record of it reaches here.
    journey = resume_for({"task": task})

    try:
        user_id = str(config.user_id)

        # Ensure browser session exists
        pool, session = await get_browser_session(runtime, user_id)

        # Delegate to ReactSubAgentRunner (ADR-062: factorized ReAct pattern)
        from src.domains.agents.tools.react_runner import (
            ReactSubAgentRunner,
            SubAgentOutcome,
            failure_code_of,
            failure_sentence,
            partial_fields,
        )

        runner = ReactSubAgentRunner(AGENT_BROWSER, "browser_agent_prompt")
        run = _run_of(runtime)
        # Agents running side by side share the root's session: one task drives its page
        # at a time (a pipeline wave already orders them, ``step_scopes.py``).
        async with session.task_lock:
            if session.awaits_an_answer_of(run):
                # What an earlier task of this run asked stands on this page — an act as
                # the person is shown it, or the page handed to them: driven elsewhere, it
                # could no longer be confirmed, nor taken.
                return _page_awaits_its_answer()
            # This loop's model has read no view yet (its first view of each tab is whole),
            # and one view takes no more of its window than any tool result does (ADR-286).
            owner, private = _served(runtime, task)
            session.begin_task(
                view_budget_tokens=tool_result_token_budget(
                    get_effective_context_window_for_slot(AGENT_BROWSER),
                    ceiling=settings.browser_ax_tree_max_tokens,
                    window_fraction=settings.react_tool_result_window_fraction,
                ),
                owner=owner,
                private_addresses=private,
            )
            current_url, _ = await session.where()
            # ONE decision for what the loop is offered and what it reads: a page is handed
            # over only where a person can take it from a card (ADR-403, ADR-284).
            handover_offered = handover_refusal(tool_runtime_context(runtime)) is None
            try:
                # The lease keeps the session from yielding to another request while the
                # task runs; lost, every later action refuses (ADR-059 amendment (e)).
                async with pool.leased(session):
                    react_result = await runner.run(
                        task=task_told(journey, task),
                        tools=page_tools_for(handover_offered=handover_offered),
                        prompt_vars=_browser_prompt_vars(
                            runtime, current_url, handover_offered=handover_offered
                        ),
                        parent_runtime=runtime,
                        thread_prefix="browser",
                        recursion_limit=settings.browser_react_max_iterations,
                    )
                # What it asks leaves with the task, under its lock: once handed up, only
                # the executor of a confirmed act acts on the page
                # (``session._refuse_while_held``).
                held_acts, handed, sign_in = await _asked(
                    session, react_result.outcome is SubAgentOutcome.ANSWERED, run
                )
            except BaseException:
                # No result, so no card: what the task held or handed waits for nobody.
                _nothing_asked(session)
                raise
        final_message = react_result.final_message

        current_url, current_title = await session.where()

        # Update Redis with final page state
        if current_url:
            await pool.update_session_redis(session.scope, current_url, current_title)

        if react_result.outcome is not SubAgentOutcome.ANSWERED:
            # Its steps may already have acted on the page: say how far it got
            # rather than let a failure read as « nothing ran » (ADR-303).
            return UnifiedToolOutput.failure(
                message=(
                    f"Browser task {failure_sentence(react_result)} after "
                    f"{react_result.iteration_count} step(s); "
                    f"current page: {current_url or 'none'}."
                    # A part that went on replaces the earlier result: what was confirmed
                    # and found before it is said with the failure, never lost with it.
                    f"{cut_short(journey)}"
                ),
                error_code=failure_code_of(react_result),
            )

        return _answered(
            task,
            restated(journey, final_message),
            (current_url, current_title),
            partial_fields(react_result),
            held_acts,
            handed,
            sign_in,
            report=final_message,
            closing=journey_end(journey),
        )

    except Exception as e:
        failure = browser_failure(e, "browser_task_error")
        # Dashboard 20 browser errors metric (non-critical).
        with suppress(Exception):
            from src.infrastructure.observability.metrics_browser import browser_errors_total

            browser_errors_total.labels(error_type=str(failure.error_code).lower()).inc()
        return failure


# The loop binds this schema, never the manifest: one wording for both (ADR-059 amendment (l)).
browser_task_tool.description = BROWSER_TASK_DESCRIPTION
