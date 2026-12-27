"""What the ReAct loop is told before it starts.

One builder per context block, each returning ``str | None`` and each
best-effort: context enriches a turn, it never gates one. ``react_setup_node``
orchestrates them and owns the injection ORDER, which is meaningful — standing
rules come first, because they govern how everything after them is used.

Split out of ``react_nodes`` (at its size cap) when memory parity was added.
The gap this module closes is the one already closed for journal directives:
a behavioural instruction that only reaches the response node can reword an
answer, never change what the loop decided to do. Memory now travels through
the SAME builder the pipeline uses (``build_psychological_profile``) — a second
implementation would drift, and drift is how the two modes came to disagree.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import structlog
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import INTERACTIVE_PAGE_TOOL_NAME
from src.core.external_content import wrap_external_content
from src.core.run_config import run_id_of
from src.core.time_utils import resolve_zone
from src.domains.agents.analysis.query_intelligence_helpers import (
    get_qi_attr,
    turn_memory_subjects,
    turn_references,
)
from src.domains.agents.analysis.resolved_references import render_reference_lines
from src.domains.agents.constants import STATE_KEY_RESOLVED_CONTEXT
from src.domains.agents.context.runtime_context import (
    runtime_context_if_running,
    runtime_owner_identity,
    runtime_user_id_str,
)
from src.domains.agents.middleware.memory_injection import build_psychological_profile
from src.domains.agents.models import MessagesState
from src.domains.agents.prompts import render_context_section
from src.domains.agents.services.analysis.skill_suppression import makes_a_page
from src.domains.agents.services.past_exchanges import past_exchanges_for_turn
from src.domains.agents.services.reference_resolver import ResolvedContext
from src.domains.agents.services.response_context import (
    fetch_user_rag_context,
    peek_response_context,
)
from src.domains.agents.sms.state_policy import guard_sms_state
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.user_message_embedding import (
    get_or_compute_embedding,
    is_trivial_message,
)
from src.infrastructure.owner_identity import owner_identity_block

logger = structlog.get_logger(__name__)


def last_user_text(state: MessagesState) -> str:
    """The most recent human message as plain text (``""`` when there is none).

    Args:
        state: Current graph state.

    Returns:
        The message text, normalized from provider block lists.
    """
    for message in reversed(state.get("messages", []) or []):
        if isinstance(message, HumanMessage):
            return coerce_content_to_text(message.content) or ""
    return ""


async def _embed_quietly(
    query: str,
    user_id: str,
    session_id: str | None,
    run_id: str,
) -> list[float] | None:
    """The shared embedding of the user message, or None if it cannot be had.

    Failure is not fatal here: ``build_psychological_profile`` falls back to the
    user's recent memories when it gets no vector, which is a worse search but
    still the user's memory. Aborting the profile instead would make the loop
    LESS memory-aware than the pipeline on exactly the days it matters.

    Args:
        query: The user message to embed.
        user_id: Owner, for cost attribution.
        session_id: Thread id, for cost attribution.
        run_id: The turn's run id, for cost attribution.

    Returns:
        The vector, or None.
    """
    from src.infrastructure.llm.embedding_context import (
        clear_embedding_context,
        set_embedding_context,
    )

    set_embedding_context(
        user_id=user_id,
        session_id=session_id or "unknown",
        run_id=run_id,
    )
    try:
        return await get_or_compute_embedding(
            message=query,
            user_id=user_id,
            session_id=session_id,
            is_conversational=True,
        )
    except Exception as exc:
        logger.warning("react_memory_embedding_failed", error=str(exc))
        return None
    finally:
        clear_embedding_context()


async def build_memory_profile_block(
    state: MessagesState,
    config: RunnableConfig,
) -> str | None:
    """The user's psychological profile — the same one the pipeline injects.

    Parity is the whole point: same builder, same settings, same triviality
    gate, same user preference. What differs is WHERE it lands — inside the
    reasoning loop, where the decision to act is taken, instead of only in the
    final synthesis, where the answer is merely worded.

    The embedding comes from the shared get-or-compute cache, so the response
    node's later call reuses it rather than paying a second time.

    Args:
        state: Current graph state.
        config: RunnableConfig carrying the user context.

    Returns:
        The profile block, or None when memory is off, unavailable or not worth
        searching for this message.
    """
    configurable = config.get("configurable", {}) or {}
    _ctx = runtime_context_if_running()
    if not (_ctx.memory_enabled if _ctx is not None else True):
        return None

    user_id = runtime_user_id_str() or ""
    query = last_user_text(state)
    if not user_id or not query:
        return None

    session_id = configurable.get("thread_id")
    # Triviality skips the EMBEDDING, never the profile — exactly the pipeline's
    # gating. A standing rule must apply to "ok" too; without a vector the
    # builder falls back to the user's recent memories, which is the right
    # degradation and the one the other mode already gets.
    embedding: list[float] | None = None
    if not is_trivial_message(query):
        embedding = await _embed_quietly(query, user_id, session_id, run_id_of(config))

    try:
        profile, _emotional_state, _debug = await build_psychological_profile(
            user_id=user_id,
            query=query,
            query_embedding=embedding,
            limit=settings.memory_max_results,
            min_score=settings.memory_min_search_score,
            session_id=session_id,
            conversation_id=_ctx.source_conversation_id if _ctx is not None else None,
            subjects=turn_memory_subjects(state),
            # Parity with the pipeline: the turn's memory judge is asked once, whichever
            # of the two builds reaches it first.
            judged=True,
        )
    except Exception as exc:  # pragma: no cover — best-effort, never gates a turn
        logger.warning("react_memory_profile_failed", error=str(exc))
        return None

    if not profile or not profile.strip():
        return None
    return profile


async def build_knowledge_block(state: MessagesState, config: RunnableConfig) -> str | None:
    """The person's knowledge spaces — the same ``<UserDocuments>`` the pipeline gets.

    Measured 2026-09-17: a kept answer holding the fact was retrieved and
    injected into the RESPONSE prompt, while the loop that decided what to
    look for never saw it and spent six iterations elsewhere. What only
    reaches the response node can reword an answer, never decide one —
    the memory-profile rule, applied to documents.

    Zero extra cost on the nominal path: the router prefetched the response
    bundle before the mode was decided, so the block is READ from it (never
    consumed — the response node pops it later). Without a prefetch — or
    when the peek exceeds the await bound, the same fallback the response
    node's pop takes — the pipeline's own fetch runs inline; a prefetched
    bundle with no document is final, no second search is paid for.

    Args:
        state: Current graph state.
        config: RunnableConfig carrying the thread id and the run id.

    Returns:
        The wrapped block, or None when there is nothing to show.
    """
    run_id = run_id_of(config, "unknown")
    try:
        bundle = await peek_response_context(run_id)
        if bundle is not None:
            content = bundle.rag_context or ""
        else:
            content, _debug = await fetch_user_rag_context(
                config=config, last_user_message=last_user_text(state), run_id=run_id
            )
    except Exception as exc:  # best-effort, never gates a turn
        logger.warning("react_knowledge_block_failed", error=str(exc))
        return None
    if not content:
        return None
    return render_context_section("rag_context", content) or None


async def _recall_inline(state: MessagesState, config: RunnableConfig, run_id: str) -> str:
    """The pipeline's own recall of earlier exchanges, asked when nothing was prefetched.

    The vector is the one the memory profile just computed for the same message (the
    shared cache), so no second provider call is paid.

    Args:
        state: Current graph state.
        config: RunnableConfig carrying the thread id.
        run_id: The turn, whose own message is never recalled.

    Returns:
        The block's content, or ``""`` when the turn has nothing to recall with.
    """
    user_id = runtime_user_id_str() or ""
    query = last_user_text(state)
    if not user_id or not query or is_trivial_message(query):
        return ""
    configurable = config.get("configurable", {}) or {}
    vector = await _embed_quietly(query, user_id, configurable.get("thread_id"), run_id)
    _ctx = runtime_context_if_running()
    return await past_exchanges_for_turn(
        user_id=user_id,
        run_id=run_id,
        vector=vector,
        discussion=_ctx.source_conversation_id if _ctx is not None else None,
        zone=resolve_zone(state.get("user_timezone")),
    )


async def build_past_exchanges_block(state: MessagesState, config: RunnableConfig) -> str | None:
    """What was said earlier, recalled — the same ``<PastExchanges>`` the answer reads (ADR-417).

    The exchange history gives back the earlier exchanges closest to what the person
    says, each line dated and attributed. Like the knowledge spaces, it has to be
    present where the search is decided: a loop that reads it only in the final
    synthesis looks again for what was already said. Read from the bundle the router
    prefetched (never consumed — the response node pops it later); without one, or
    when the peek exceeds its await bound, the pipeline's own builder runs inline. A
    prefetched bundle that recalled nothing is final.

    Args:
        state: Current graph state.
        config: RunnableConfig carrying the thread id and the run id.

    Returns:
        The wrapped block, or None when nothing is recalled.
    """
    run_id = run_id_of(config, "unknown")
    try:
        bundle = await peek_response_context(run_id)
        if bundle is not None:
            content = bundle.past_exchanges
        else:
            content = await _recall_inline(state, config, run_id)
    except Exception as exc:  # best-effort, never gates a turn
        logger.warning("react_past_exchanges_block_failed", error_type=type(exc).__name__)
        return None
    return render_context_section("past_exchanges", content) or None


def build_owner_identity_block() -> str | None:
    """Who the person is (ADR-412), under the response's own section and rule.

    The loop reads the person's mail, events and calls like the pipeline's planner and
    answer: it is told the same identity in the same words (knowledge parity), from the
    run's context, never the graph state.

    Returns:
        The wrapped block, or None when the account states nothing.
    """
    return (
        render_context_section("owner_identity", owner_identity_block(runtime_owner_identity()))
        or None
    )


def with_owner_identity_block(system_blocks: Sequence[str]) -> list[str]:
    """The blocks one model call sends, told who the person is right after the prompt.

    Who the person is governs how every block after it is read, so it leads the
    context (ADR-412). It is rendered for each CALL, never kept with the turn's other
    blocks: ``react_system_blocks`` is graph state, so a checkpoint, written in clear,
    while the phone number is encrypted at rest in ``users``.

    Args:
        system_blocks: The turn's blocks (``react_system_blocks``): the rendered
            prompt first, then the context blocks.

    Returns:
        A new list; the blocks unchanged when nothing is known or no prompt leads.
    """
    blocks = list(system_blocks)
    identity = build_owner_identity_block()
    if identity is None or not blocks:
        return blocks
    return [blocks[0], identity, *blocks[1:]]


def build_reference_resolution_block(state: MessagesState) -> str | None:
    """This turn's resolved references, in the pipeline's own section and wording.

    Read from the turn's QueryIntelligence (fresh every turn), rendered by
    ``render_context_section`` so both execution modes read ONE description
    (ADR-284, ADR-120 amendment 2026-10-11).

    Args:
        state: Current graph state.

    Returns:
        The block, or None when nothing was resolved.
    """
    lines = render_reference_lines(turn_references(state))
    return render_context_section("resolved_references", lines) or None


def _designates(context: object) -> bool:
    """Whether a resolved context carries the item(s) the turn designates."""
    return isinstance(context, dict) and bool(context.get("items"))


async def build_designated_items_block(state: MessagesState) -> str | None:
    """The shown item(s) this turn designates — what the planner reads (ADR-367).

    « Reply to the second one », « reply to Marc's email », the option the
    person chose when asked: the router resolves them into the turn's
    ``resolved_context``, which the pipeline's planner reads as « context from
    previous results ». The loop never received it and searched again — the
    defect of 2026-10-29 in the other execution mode (invariant 3: the loop
    knows what the pipeline knows). Same renderer as the planner
    (``ResolvedContext.to_llm_context``), read from the state the SMS policy
    guarded (the planner's own guard), and wrapped as external content: a
    subject or a sender is a third party's text.

    Args:
        state: Current graph state.

    Returns:
        The block, or None when the turn designates no shown item.
    """
    if not _designates(state.get(STATE_KEY_RESOLVED_CONTEXT)):
        return None
    # The SMS policy may read the database: guarded only when there is an item to show.
    context = (await guard_sms_state(state)).get(STATE_KEY_RESOLVED_CONTEXT)
    if not isinstance(context, dict) or not _designates(context):
        return None
    text = ResolvedContext.from_dict(context).to_llm_context()
    wrapped = wrap_external_content(text, "conversation", "designated_items")
    return render_context_section("designated_items", wrapped, "react_context_lines") or None


async def build_user_model_block() -> str | None:
    """User-model portrait — ambient diffusion (ADR-079).

    Brief format (two or three sentences under JOURNAL_PORTRAIT_BRIEF_MAX_TOKENS)
    injected once at setup so the loop carries the same posture as the pipeline
    mode. The person is read from the ambient runtime context (ADR-231).

    Returns:
        The portrait block, or None.
    """
    if not getattr(settings, "journals_enabled", False):
        return None
    try:
        _ctx = runtime_context_if_running()
        if not (_ctx.journals_enabled if _ctx is not None else False):
            return None
        user_id = runtime_user_id_str() or ""
        if not user_id:
            return None
        from src.domains.journals.portrait_builder import build_journal_user_model_block

        return await build_journal_user_model_block(user_id=user_id, format="brief", flow="react")
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("react_user_model_block_failed", error=str(exc))
        return None


async def build_journal_directives_block(
    state: MessagesState,
    config: RunnableConfig,
) -> str | None:
    """Operational journal directives (L1/L2) — the cross-mode gap, closed.

    A bounded set injected ONCE at setup (count cap, no truncation) so the loop
    is guided like the pipeline planner. L0/L3 are excluded by default inside
    ``build_journal_context``. Deferred self-evaluation stays anchored to the
    response node and is deliberately not duplicated here.

    Args:
        state: Current graph state.
        config: RunnableConfig carrying the user context.

    Returns:
        The directives block, or None.
    """
    if not getattr(settings, "journals_enabled", False):
        return None
    try:
        configurable = config.get("configurable", {}) or {}
        user_id = runtime_user_id_str() or ""
        max_directives = settings.journal_react_context_max_entries
        query = last_user_text(state)
        _ctx = runtime_context_if_running()
        if not ((_ctx.journals_enabled if _ctx is not None else False) and user_id):
            return None
        if max_directives <= 0 or not query:
            return None

        from src.domains.journals.context_builder import build_journal_context
        from src.infrastructure.database.session import get_db_context

        async with get_db_context() as journal_db:
            # B-08 decision (2026-08-19): the journal ids are deliberately
            # discarded — the response-flow injection (same turn) is the
            # instance evaluated by the T→T+1 loop; this in-loop copy only
            # steers the ReAct reasoning.
            directives_block, _debug, _ids = await build_journal_context(
                user_id=user_id,
                query=query,
                db=journal_db,
                session_id=configurable.get("thread_id"),
                max_results_override=max_directives,
                truncate_to_budget=False,
            )
        return directives_block or None
    except Exception as exc:  # pragma: no cover — best-effort
        logger.warning("react_journal_directives_failed", error=str(exc))
        return None


def build_skills_catalog_block() -> str | None:
    """Active skills catalogue (L1), same filtered set as the pipeline planner.

    The person is read from the ambient runtime context (ADR-231).

    Returns:
        The catalogue block, or None.
    """
    if not getattr(settings, "skills_enabled", False):
        return None
    from src.core.context import active_skills_ctx
    from src.domains.skills.injection import build_skills_catalog

    catalog = build_skills_catalog(
        user_id=runtime_user_id_str() or "",
        active_skills=active_skills_ctx.get(),
    )
    if not catalog:
        return None
    return f"<AvailableSkills>\n{catalog}\n</AvailableSkills>"


def _turn_makes_a_page(state: MessagesState) -> bool:
    """Whether the analyzer settled this turn on making a page (ADR-370)."""
    return makes_a_page(get_qi_attr(state, "domains", default=[]) or [])


def build_page_request_block(state: MessagesState, tool_names: Sequence[str]) -> str | None:
    """Say where the loop decides that this turn makes a page (ADR-370).

    The analyzer's verdict never reaches the loop by itself: among every tool, it
    played the game in text on two real turns out of six, and said the conversation
    could not run one. It names a tool only when that tool is bound.

    Args:
        state: Current graph state.
        tool_names: The tools bound for this turn.

    Returns:
        The block, or None.
    """
    if not _turn_makes_a_page(state) or INTERACTIVE_PAGE_TOOL_NAME not in tool_names:
        return None
    return (
        render_context_section("make_page", INTERACTIVE_PAGE_TOOL_NAME, "react_context_lines")
        or None
    )


async def build_degradations_block() -> str | None:
    """Currently degraded capabilities (ADR-247, pillar 7).

    Lets the agent route around a KNOWN outage instead of discovering it by
    timeout. Empty on a healthy platform (zero tokens), fail-open by
    construction — the advisor never raises.

    Returns:
        The degradations block, or None on a healthy platform.
    """
    from src.domains.diagnostics.advisor import (
        format_degradations_block,
        get_active_degradations,
    )

    return format_degradations_block(await get_active_degradations()) or None


async def build_mcp_auth_notices_block() -> str | None:
    """User MCP servers awaiting re-authentication (2026-09-02 incident).

    A server marked ``auth_required`` is filtered out of tool registration
    (``get_enabled_active_for_user`` only loads ``active`` rows), so without
    this block the model cannot distinguish "this capability does not exist"
    from "this capability is one reconnection away" — and it asserted the
    former to the user. Best-effort: never raises, zero tokens when every
    server is connected.

    Returns:
        The notice block naming the disconnected servers and the remedy, or
        None when everything is connected (or the lookup fails).
    """
    if not getattr(settings, "mcp_user_enabled", False):
        return None
    try:
        user_id = runtime_user_id_str() or ""
        if not user_id:
            return None
        from uuid import UUID

        # Port on the MCP infrastructure — the agents domain must not import
        # the user_mcp domain directly (F009: no new domain cycle).
        from src.infrastructure.mcp.auth import list_auth_required_server_names

        server_names = await list_auth_required_server_names(UUID(user_id))
        if not server_names:
            return None
        names = ", ".join(f"'{name}'" for name in server_names)
        return (
            "<MCPServersNeedingReconnection>\n"
            "These user-connected MCP servers are temporarily unavailable "
            f"because their authentication expired: {names}. Their tools are "
            "NOT attached this turn. If the user asks for something these "
            "servers provide, do not say the capability does not exist - "
            "tell them to reconnect the server in Settings > MCP servers.\n"
            "</MCPServersNeedingReconnection>"
        )
    except Exception as exc:
        logger.warning("react_mcp_auth_notices_block_failed", error=str(exc))
        return None


@dataclass(frozen=True)
class SetupBlocks:
    """What the setup node mounts after the system prompt, and what it says about it."""

    blocks: list[str]
    has_memory: bool
    has_knowledge: bool
    skills_catalog: str


async def build_setup_blocks(state: MessagesState, config: RunnableConfig) -> SetupBlocks:
    """The context blocks of a ReAct turn, in injection ORDER.

    The order is meaningful: standing rules lead, because they govern how
    everything after them is used. Each builder is best-effort and returns
    None when it has nothing to say (zero tokens).

    Args:
        state: Current graph state.
        config: RunnableConfig carrying the user context.

    Returns:
        The non-empty blocks and the flags the setup log reports.
    """
    # Memory parity with the pipeline (2026-08-28): a behavioural rule that
    # only reaches the response node can reword a promise, never turn it
    # into an action. It has to be present where the decision is taken.
    memory_block = await build_memory_profile_block(state, config)
    # Knowledge parity (2026-09-17): the person's documents and kept answers,
    # read from the bundle the router prefetched — where the search is decided.
    knowledge_block = await build_knowledge_block(state, config)
    # Making is not playing (ADR-370): shown the catalogue, the loop ran the skill
    # of a neighbouring game on a turn the analyzer had routed to the page.
    skills_catalog = "" if _turn_makes_a_page(state) else build_skills_catalog_block() or ""
    from src.domains.agents.services.card_composition_prompt import build_card_composition_block

    # Who the person is is not among them: it is placed at each call, never kept in
    # the state (``with_owner_identity_block``, ADR-412).
    ordered = [
        build_card_composition_block(),
        memory_block,
        build_reference_resolution_block(state),
        await build_designated_items_block(state),
        await build_user_model_block(),
        await build_journal_directives_block(state, config),
        knowledge_block,
        # What was said earlier about it, dated and attributed (ADR-417): retrieved
        # reference, read beside the documents.
        await build_past_exchanges_block(state, config),
        skills_catalog,
        await build_degradations_block(),
        await build_mcp_auth_notices_block(),
    ]
    return SetupBlocks(
        blocks=[block for block in ordered if block],
        has_memory=bool(memory_block),
        has_knowledge=bool(knowledge_block),
        skills_catalog=skills_catalog,
    )
