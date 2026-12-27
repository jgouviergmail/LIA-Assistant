"""
Draft Executor Service - Data Registry LOT 5.4 Write Operations

Executes confirmed drafts after user approval via HITL.

Architecture:
    1. draft_critique_node sets draft_action_result in state (confirm/edit/cancel)
    2. response_node calls execute_draft_if_confirmed()
    3. Function routes to appropriate execute_*_draft() function
    4. Execution result added to agent_results for response synthesis

Flow:
    draft_critique_node → state["draft_action_result"] = {action: "confirm", ...}
    → response_node → execute_draft_if_confirmed()
    → execute_email_draft() / execute_contact_draft() / execute_event_draft()
    → result → agent_results["draft_execution"] = {...}

Dependency Injection:
    Uses ToolDependencies from the typed run context (ADR-231), which provides
    access to ConnectorService and DB session (same as tools).

Generic Pattern:
    DraftExecutor uses a registry of executor functions per draft_type.
    This makes it easy to add new draft types (e.g., tasks, notes).

References:
    - draft_critique_node.py: Sets draft_action_result
    - calendar_tools.py: execute_event_draft()
    - email_draft_execution.py: execute_email_draft()
    - contacts_draft_executors.py: execute_contact_draft()
    - dependencies.py: ToolDependencies container

Created: 2025-11-26
Data Registry LOT 5.4: Write Operations
"""

from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Literal

import structlog
from langchain_core.runnables import RunnableConfig

from src.core.field_names import FIELD_ERROR_CODE, FIELD_SUCCESS
from src.core.i18n import resolve_language
from src.core.i18n_drafts import get_draft_error_message
from src.domains.agents.api.resident_scope import current_resident_session
from src.domains.agents.context.access import get_tcm_session
from src.domains.agents.context.runtime_context import (
    runtime_context_if_running,
)
from src.domains.agents.drafts.models import DraftAction
from src.domains.agents.effects.digest import draft_digest
from src.domains.agents.effects.draft_approval import (
    DRAFT_CRITIQUE_KIND,
    EXTERNAL_KEY_AUTHORIZATION_KIND,
    MESSAGE_WAIVER_KIND,
    RESIDENT_CONFIRMATION_KIND,
    STANDING_AUTHORIZATION_KIND,
)
from src.domains.agents.effects.runtime import EffectAlreadyClaimed
from src.domains.agents.effects.scope import effect_scope, scope_from_config
from src.domains.agents.services.draft_execution_result import (
    DraftExecutionResult as DraftExecutionResult,
)
from src.domains.agents.services.draft_executor_registry import ensure_executors_registered
from src.domains.agents.services.draft_executor_types import (
    EXECUTOR_REGISTRY,
    REFUSAL_RELEASES,
    register_executor,
)
from src.domains.agents.services.draft_result_adaptation import (
    count_draft_results,
    incomplete_draft_result,
    raised_failure,
    refusal_message,
)
from src.infrastructure.observability.metrics_agents import (
    registry_drafts_executed_total,
)

if TYPE_CHECKING:
    from src.domains.agents.context.access import TcmSession

logger = structlog.get_logger(__name__)

#: The kinds the dispatch node writes when something answered a card in the person's
#: place: their grants or their own message's words (ADR-418), or a Complete key (ADR-420).
_ANSWERED_WITHOUT_ITS_CARD = frozenset(
    {STANDING_AUTHORIZATION_KIND, MESSAGE_WAIVER_KIND, EXTERNAL_KEY_AUTHORIZATION_KIND}
)


# The registry lives in `draft_executor_types` and its population in
# `draft_executor_registry` (file-size ratchet: this engine must not grow with
# every new draft type). Import them under their real names — an underscore
# alias used to exist here for callers of the pre-extraction private names, and
# it was a trap: `patch("draft_executor._EXECUTOR_REGISTRY", {...})` rebinds the
# ALIAS while `_execute_confirmed_draft` reads `EXECUTOR_REGISTRY`, so the patch
# silently did nothing and eleven tests ran the REAL email executor against a
# real connector resolution. One name, the one the engine reads.


# SSE side channel for the executor currently running.
#
# The executor contract is `(draft_content, user_id, deps)` — no config — but a
# long-running executor (a DevOps task takes 30 s and more) needs the same
# progress channel its tool had, or confirming a draft turns a streamed action
# into a silent wait. A ContextVar carries it without changing a signature
# shared by 19 executors; it is set around the call and always reset, so
# concurrent runs never see each other's queue.
_CURRENT_SIDE_CHANNEL_QUEUE: ContextVar[Any | None] = ContextVar(
    "draft_executor_side_channel_queue", default=None
)


def get_current_side_channel_queue() -> Any | None:
    """Return the SSE side-channel queue of the running draft executor.

    Returns:
        The queue when the executor runs inside a streamed graph run, else None
        (background execution, tests) — callers must treat it as optional.
    """
    return _CURRENT_SIDE_CHANNEL_QUEUE.get()


def _approved(result: DraftExecutionResult, decision: Mapping[str, Any]) -> DraftExecutionResult:
    """Hand a confirmed draft's result what the person approved.

    The card of the outcome — done, refused or failed — is the card the person
    confirmed (owner rule 2026-12-08), drawn again from what they approved. An
    application command's data is a strict outcome that never carries its draft
    (ADR-410), and a failed draft of any type carried nothing: its card named
    nothing. The content reaches the RECORD only; the executor's data is kept.

    Args:
        result: The decision's result.
        decision: The decided draft (``draft_content`` is what was approved).

    Returns:
        The same result, carrying the approved content when the decision holds one.
    """
    content = decision.get("draft_content")
    if isinstance(content, dict):
        result.draft_content = content
    return result


def _approval_of(decision: Mapping[str, Any], draft_id: str) -> dict[str, str]:
    """How the act was approved: by the person's grants or words (ADR-418), else this card.

    Only a kind the dispatch node writes in the person's place is read from the decision;
    every other decision is the answer to the card that showed this draft — the person's,
    or, in a turn the holder of a lived-in account started, that model's own, filed under
    its own kind and never as a person's. Either way the draft is the reference: the
    strict families run only on an approval bound to the draft they execute
    (``valid_draft_approval``).

    Args:
        decision: The decided draft.
        draft_id: Its identifier, the reference of the approval.

    Returns:
        The ``approval_kind`` and ``approval_ref`` the effect is filed under.
    """
    kind = decision.get("approval_kind")
    if kind not in _ANSWERED_WITHOUT_ITS_CARD:
        kind = (
            RESIDENT_CONFIRMATION_KIND
            if current_resident_session() is not None
            else DRAFT_CRITIQUE_KIND
        )
    return {"approval_kind": str(kind), "approval_ref": draft_id}


async def execute_draft_if_confirmed(
    draft_action_result: dict[str, Any] | None,
    config: RunnableConfig,
    run_id: str,
    user_language: str | None = None,
) -> DraftExecutionResult | None:
    """
    Execute draft if user confirmed via HITL.

    Data Registry LOT 5.4: Main entry point for draft execution.
    Called by response_node after draft_critique_node sets draft_action_result.

    Args:
        draft_action_result: State from draft_critique_node with:
            - action: "confirm" | "edit" | "cancel"
            - draft_id: Draft identifier
            - draft_type: Type of draft
            - draft_content: Draft content dict
        config: RunnableConfig with metadata (user_id); dependencies come from the run context
        run_id: Run ID for logging
        user_language: User's language for localized messages (default: the declared language)

    Returns:
        DraftExecutionResult if action requires response, None if no action needed

    Note:
        - "confirm" → Execute draft via executor function
        - "edit" → Return result indicating edit in progress (re-critique)
        - "cancel" → Return result indicating cancellation
    """
    user_language = resolve_language(user_language)
    ensure_executors_registered()

    if not draft_action_result:
        return None

    action = draft_action_result.get("action")
    draft_id = draft_action_result.get("draft_id", "unknown")
    draft_type = draft_action_result.get("draft_type", "unknown")

    logger.info(
        "draft_executor_processing",
        run_id=run_id,
        action=action,
        draft_id=draft_id,
        draft_type=draft_type,
    )

    if action == "confirm":
        return _approved(
            await _execute_confirmed_draft(draft_action_result, config, run_id, user_language),
            draft_action_result,
        )

    elif action == DraftAction.CONFIRM_BATCH.value:
        return await _execute_confirmed_batch(draft_action_result, config, run_id, user_language)

    elif action == "edit":
        # Edit means user wants to modify - this triggers re-critique
        # Return result so response_node knows what happened
        return DraftExecutionResult(
            success=True,
            draft_id=draft_id,
            draft_type=draft_type,
            action="edit",
            result_data={"needs_reconfirmation": True},
            user_language=user_language,
        )

    elif action == "cancel":
        if draft_type == "application_action":
            from src.domains.agents.application.cancellation import withdraw_application_draft

            if not await withdraw_application_draft(draft_id):
                # The command was no longer pending: it may be running, so the
                # card says so and never « cancelled » (ADR-339).
                refusal: dict[str, object] = {
                    FIELD_SUCCESS: False,
                    FIELD_ERROR_CODE: "CANCELLATION_UNAVAILABLE",
                }
                return _approved(
                    DraftExecutionResult(
                        success=False,
                        draft_id=draft_id,
                        draft_type=draft_type,
                        action="cancel",
                        result_data=refusal,
                        error=refusal_message(refusal, user_language),
                        user_language=user_language,
                    ),
                    draft_action_result,
                )
        # User cancelled - return cancellation result for response
        await _release_refused(draft_action_result)
        registry_drafts_executed_total.labels(
            draft_type=draft_type,
            outcome="cancelled",
        ).inc()

        # What was cancelled travels with the cancel, as a batch's entries do:
        # its account names the act (``describe_execution_result``).
        return DraftExecutionResult(
            success=True,
            draft_id=draft_id,
            draft_type=draft_type,
            action="cancel",
            result_data={"_draft_content": draft_action_result.get("draft_content") or {}},
            user_language=user_language,
        )

    else:
        logger.warning(
            "draft_executor_unknown_action",
            run_id=run_id,
            action=action,
            draft_id=draft_id,
        )
        return None


# Canonical per-domain id-key convention. Single source of truth: adding a new
# domain here + one draft type → tcm_domain row below is enough.
_DOMAIN_ID_KEYS: dict[str, tuple[str, ...]] = {
    "events": ("event_id",),
    "contacts": ("resource_name",),
    "tasks": ("task_id",),
    "emails": ("message_id", "id"),
    "tickets": ("ticket_id",),  # Workboard (ADR-276): the draft and the executor both name it
}

# Draft type → TCM domain (plural key used by namespace).
_DRAFT_TYPE_TO_TCM_DOMAIN: dict[str, str] = {
    # Create
    "event": "events",
    "contact": "contacts",
    "task": "tasks",
    "email": "emails",
    "email_reply": "emails",
    "email_forward": "emails",
    "mailbox_draft_send": "emails",  # the draft became this message (ADR-344)
    # Update
    "event_update": "events",
    "event_answer": "events",
    "contact_update": "contacts",
    "task_update": "tasks",
    # Delete
    "event_delete": "events",
    "contact_delete": "contacts",
    "task_delete": "tasks",
    "email_delete": "emails",
    "ticket_delete": "tickets",
}

# Derived from _DOMAIN_ID_KEYS — never edit by hand.
_DRAFT_TYPE_TO_ID_KEYS: dict[str, tuple[str, ...]] = {
    draft_type: _DOMAIN_ID_KEYS[domain] for draft_type, domain in _DRAFT_TYPE_TO_TCM_DOMAIN.items()
}


DraftFamily = Literal["create", "update", "delete"]


def _classify_draft_type(draft_type: str) -> DraftFamily:
    """Return the draft family.

    Args:
        draft_type: Canonical draft type string (e.g. "event_update").

    Returns:
        "delete" for `*_delete`, "update" for `*_update`, else "create".
    """
    if draft_type.endswith("_delete"):
        return "delete"
    if draft_type.endswith("_update"):
        return "update"
    return "create"


def _extract_item_id(
    draft_type: str,
    draft_content: dict[str, Any],
    result_data: dict[str, Any] | None,
) -> str | None:
    """Extract the canonical item id for a draft type.

    Prefers result_data (post-execution fresh id) over draft_content.

    Args:
        draft_type: Canonical draft type string (e.g. "event_delete").
        draft_content: Original draft content payload.
        result_data: Executor return value, may be None.

    Returns:
        The first non-empty value found among the id keys declared for the
        draft type, stringified. None when no id can be found.
    """
    keys = _DRAFT_TYPE_TO_ID_KEYS.get(draft_type, ())
    sources = (result_data or {}, draft_content)
    for source in sources:
        for key in keys:
            value = source.get(key)
            if value:
                return str(value)
    return None


async def _set_current_from_merged(
    session: TcmSession,
    domain: str,
    merged_item: dict[str, Any],
) -> None:
    """Write merged_item as the current_item for the given domain.

    Shared by create and update handlers. Uses set_by="auto" since the write
    is triggered by HITL approval, not an explicit user "focus" action.

    Args:
        session: Active TCM session (manager + store + identifiers).
        domain: TCM domain (plural key, e.g. "events").
        merged_item: Full post-execution item payload.
    """
    await session.manager.set_current_item(
        user_id=session.user_id,
        session_id=session.session_id,
        domain=domain,
        item=merged_item,
        set_by="auto",
        turn_id=0,
        store=session.store,
    )


async def _sync_create(
    session: TcmSession,
    domain: str,
    merged_item: dict[str, Any],
    draft_type: str,
    run_id: str,
) -> None:
    """CREATE family → set current only. List is untouched (item wasn't in it).

    Args:
        session: Active TCM session.
        domain: TCM domain (plural key).
        merged_item: Post-execution item payload.
        draft_type: Draft type, for logging correlation.
        run_id: Run ID, for logging correlation.
    """
    await _set_current_from_merged(session, domain, merged_item)
    logger.info(
        "tcm_sync_after_create",
        run_id=run_id,
        draft_type=draft_type,
        domain=domain,
    )


async def _sync_update(
    session: TcmSession,
    domain: str,
    item_id: str | None,
    merged_item: dict[str, Any],
    draft_type: str,
    run_id: str,
) -> None:
    """UPDATE family → set current AND propagate merged payload to list in place.

    Args:
        session: Active TCM session.
        domain: TCM domain (plural key).
        item_id: Canonical item id; required for list propagation.
        merged_item: Post-execution item payload.
        draft_type: Draft type, for logging correlation.
        run_id: Run ID, for logging correlation.
    """
    await _set_current_from_merged(session, domain, merged_item)
    updated_in_list = False
    if item_id:
        updated_in_list = await session.manager.update_item_in_list(
            user_id=session.user_id,
            session_id=session.session_id,
            domain=domain,
            item_id=item_id,
            updated_item=merged_item,
            store=session.store,
        )
    logger.info(
        "tcm_sync_after_update",
        run_id=run_id,
        draft_type=draft_type,
        domain=domain,
        item_id=item_id,
        propagated_to_list=updated_in_list,
    )


async def _sync_delete(
    session: TcmSession,
    domain: str,
    item_id: str | None,
    draft_type: str,
    run_id: str,
) -> None:
    """DELETE family → remove from list; clear current if the deleted item was focused.

    Args:
        session: Active TCM session.
        domain: TCM domain (plural key).
        item_id: Canonical item id; no-op if None.
        draft_type: Draft type, used for logging and current-item matching.
        run_id: Run ID, for logging correlation.
    """
    if not item_id:
        logger.debug(
            "tcm_sync_delete_skipped_no_item_id",
            run_id=run_id,
            draft_type=draft_type,
        )
        return

    removed = await session.manager.remove_item_from_list(
        user_id=session.user_id,
        session_id=session.session_id,
        domain=domain,
        item_id=item_id,
        store=session.store,
    )

    # Safety net: if the item wasn't in the list but was current (direct-fetch
    # flow with no prior search), explicitly clear current.
    if not removed:
        current = await session.manager.get_current_item(
            user_id=session.user_id,
            session_id=session.session_id,
            domain=domain,
            store=session.store,
        )
        if current and _current_matches_id(current, item_id, draft_type):
            await session.manager.clear_current_item(
                user_id=session.user_id,
                session_id=session.session_id,
                domain=domain,
                store=session.store,
            )

    logger.info(
        "tcm_sync_after_delete",
        run_id=run_id,
        draft_type=draft_type,
        domain=domain,
        item_id=item_id,
        list_had_item=removed,
    )


def _current_matches_id(current: dict[str, Any], item_id: str, draft_type: str) -> bool:
    """Check whether current_item points at the given item id.

    Matching uses the draft type's canonical id keys plus a generic "id"
    fallback, to tolerate both raw API payloads and TCM-enriched items.

    Args:
        current: current_item payload from TCM.
        item_id: Canonical id string to compare against.
        draft_type: Draft type used to look up the id keys.

    Returns:
        True if any id key on ``current`` matches ``item_id``.
    """
    keys = _DRAFT_TYPE_TO_ID_KEYS.get(draft_type, ())
    return any(str(current.get(k, "")) == item_id for k in keys) or (
        str(current.get("id", "")) == item_id
    )


async def _sync_tcm_after_draft_execution(
    draft_type: str,
    draft_content: dict[str, Any],
    result_data: dict[str, Any] | None,
    config: RunnableConfig,
    run_id: str,
) -> None:
    """Propagate draft execution to the TCM (list + current) per draft family.

    Dispatches to a family-specific handler (create / update / delete) and
    enforces the invariant "current = last manipulated/searched/evoked".
    Failures are caught and logged — this side-effect never blocks draft
    execution.

    Args:
        draft_type: Draft type (e.g., "event_update", "task_delete").
        draft_content: Original draft content (contains canonical ids).
        result_data: Execution result with enriched item data.
        config: RunnableConfig with user_id and thread_id in configurable.
        run_id: Run ID for logging correlation.
    """
    domain = _DRAFT_TYPE_TO_TCM_DOMAIN.get(draft_type)
    if not domain:
        return

    try:
        session = await get_tcm_session(config)
        if session is None:
            return

        item_id = _extract_item_id(draft_type, draft_content, result_data or {})
        family = _classify_draft_type(draft_type)

        if family == "delete":
            await _sync_delete(session, domain, item_id, draft_type, run_id)
        else:
            if not result_data:
                return
            merged_item = {**draft_content, **result_data}
            if family == "update":
                await _sync_update(session, domain, item_id, merged_item, draft_type, run_id)
            else:  # create
                await _sync_create(session, domain, merged_item, draft_type, run_id)

    except Exception as error:
        logger.error(
            "tcm_sync_after_draft_failed",
            run_id=run_id,
            draft_type=draft_type,
            error_type=type(error).__name__,
        )


async def _execute_confirmed_draft(
    draft_action_result: dict[str, Any],
    config: RunnableConfig,
    run_id: str,
    user_language: str | None = None,
) -> DraftExecutionResult:
    """
    Execute a confirmed draft using ToolDependencies from config.

    Args:
        draft_action_result: Confirmation result from draft_critique_node
        config: RunnableConfig (thread plumbing); ToolDependencies come from the run context
        run_id: Run ID for logging
        user_language: User's language for localized messages

    Returns:
        DraftExecutionResult with execution outcome
    """
    user_language = resolve_language(user_language)
    draft_id = draft_action_result.get("draft_id", "unknown")
    draft_type = draft_action_result.get("draft_type", "unknown")
    draft_content = draft_action_result.get("draft_content", {})

    logger.info(
        "draft_executor_executing",
        run_id=run_id,
        draft_id=draft_id,
        draft_type=draft_type,
        content_keys=list(draft_content.keys()),
    )

    # Get executor for this draft type
    executor_fn = EXECUTOR_REGISTRY.get(draft_type)

    if not executor_fn:
        logger.error(
            "draft_executor_no_executor",
            run_id=run_id,
            draft_type=draft_type,
            available_types=list(EXECUTOR_REGISTRY.keys()),
        )
        registry_drafts_executed_total.labels(
            draft_type=draft_type,
            outcome="failed",
        ).inc()

        return DraftExecutionResult(
            success=False,
            draft_id=draft_id,
            draft_type=draft_type,
            action="confirm",
            # The card shows ``error`` as written: an internal fault reads the
            # person's sentence, its facts are in the log line above.
            error=get_draft_error_message(user_language),
            user_language=user_language,
        )

    # ADR-231: dependencies AND identity ride on the run context, so it is
    # read once and the guard below narrows it for everything that follows.
    run_context = runtime_context_if_running()
    deps = run_context.deps if run_context is not None else None
    if run_context is None or not deps:
        logger.error(
            "draft_executor_no_deps",
            run_id=run_id,
            draft_id=draft_id,
            config_keys=list(config.get("configurable", {}).keys()),
        )
        registry_drafts_executed_total.labels(
            draft_type=draft_type,
            outcome="failed",
        ).inc()

        return DraftExecutionResult(
            success=False,
            draft_id=draft_id,
            draft_type=draft_type,
            action="confirm",
            error=get_draft_error_message(user_language),
            user_language=user_language,
        )

    # There is no "missing user" state left to handle. The guard above has
    # already returned when there is no run, and `LiaRuntimeContext.user_id` is
    # a mandatory `uuid.UUID`. The
    # metadata fallback that used to live here — and the error branch behind
    # it — became unreachable the day dependencies moved onto the context.
    # Reading metadata again would reintroduce a second authority on who acts.
    user_id = run_context.user_id

    try:
        # Execute draft using the registered executor
        # Executor functions have signature: (draft_content, user_id, deps) -> result_dict
        token = _CURRENT_SIDE_CHANNEL_QUEUE.set(run_context.side_channel_queue)
        try:
            # ADR-263: the authority this effect runs under. The user confirmed
            # THIS draft, so the scope says so and carries the digest of what
            # they were shown — and ``draft_id`` is the key that makes one
            # confirmation one execution (measured: it used to make two).
            with effect_scope(
                scope_from_config(
                    config,
                    idempotency_key=f"draft:{draft_id}",
                    approved=True,
                    **_approval_of(draft_action_result, draft_id),
                    draft_digest=draft_digest(draft_content),
                    # The caller HOLDS the run id; a resume's config does not
                    # carry one, and guessing filed the effect under the thread.
                    run_id=run_id,
                )
            ):
                result_data = await executor_fn(draft_content, user_id, deps)
        finally:
            _CURRENT_SIDE_CHANNEL_QUEUE.reset(token)

        incomplete = incomplete_draft_result(
            draft_id, draft_type, result_data, user_language, registry_drafts_executed_total
        )
        if incomplete is not None:
            return incomplete

        registry_drafts_executed_total.labels(
            draft_type=draft_type,
            outcome="success",
        ).inc()

        logger.info(
            "draft_executor_success",
            run_id=run_id,
            draft_id=draft_id,
            draft_type=draft_type,
            result_keys=list(result_data.keys()) if result_data else [],
        )

        # Enrich result_data with draft_content for comprehensive post-HITL display
        # This allows _format_draft_execution_result to show ALL attributes
        if draft_type != "application_action" and result_data and isinstance(result_data, dict):
            result_data["_draft_content"] = draft_content

        # Propagate execution to TCM (list + current) per draft family.
        # Create/update → set current + update list in place.
        # Delete → remove from list + clear current if match.
        await _sync_tcm_after_draft_execution(
            draft_type, draft_content, result_data, config, run_id
        )

        return DraftExecutionResult(
            success=True,
            draft_id=draft_id,
            draft_type=draft_type,
            action="confirm",
            result_data=result_data,
            user_language=user_language,
        )

    except EffectAlreadyClaimed as already:
        from src.core.i18n_drafts import get_draft_already_claimed_message

        # ADR-263: the same action is on record without a result, so it was not
        # repeated. That is a failure to report, never a success to invent —
        # and it is the ONE failure whose sentence the user needs to be exact.
        registry_drafts_executed_total.labels(
            draft_type=draft_type,
            outcome="failed",
        ).inc()

        logger.warning(
            "draft_executor_already_claimed",
            run_id=run_id,
            draft_id=draft_id,
            draft_type=draft_type,
            served_status=already.status,
        )

        return DraftExecutionResult(
            success=False,
            draft_id=draft_id,
            draft_type=draft_type,
            action="confirm",
            error=get_draft_already_claimed_message(user_language),
            user_language=user_language,
        )

    except Exception as e:
        registry_drafts_executed_total.labels(
            draft_type=draft_type,
            outcome="failed",
        ).inc()

        logger.error(
            "draft_executor_failed",
            run_id=run_id,
            draft_id=draft_id,
            draft_type=draft_type,
            error_type=type(e).__name__,
        )
        failure = raised_failure(e)

        return DraftExecutionResult(
            success=False,
            draft_id=draft_id,
            draft_type=draft_type,
            action="confirm",
            result_data=failure,
            error=refusal_message(failure, user_language),
            user_language=user_language,
        )


async def _release_refused(draft: dict[str, Any]) -> None:
    """End what a refused draft held for the person's answer.

    Most drafts hold nothing while they wait. A browsing act holds its page as the person
    is shown it, a page handed to them holds its waiting request: the executor ends that
    hold once the draft is confirmed, and a refusal ends it here (``REFUSAL_RELEASES``,
    ADR-059 amendment (k)). Best effort: the person's refusal stands whatever the release
    meets.

    Args:
        draft: The refused draft's decision entry.
    """
    draft_type = str(draft.get("draft_type") or "")
    release = REFUSAL_RELEASES.get(draft_type)
    if release is None:
        return
    try:
        await release(dict(draft.get("draft_content") or {}))
    except Exception:
        logger.exception("draft_refusal_release_failed", draft_type=draft_type)


async def _execute_confirmed_batch(
    draft_action_result: dict[str, Any],
    config: RunnableConfig,
    run_id: str,
    user_language: str | None = None,
) -> DraftExecutionResult:
    """
    Execute a batch of decided drafts — a FOR_EACH lot or a sequence.

    Entries run in order, each under its own type. An entry the person
    CANCELLED (ADR-288: a sequence of independent drafts decided one at a
    time) is never run and never dropped: it keeps its row, marked
    ``cancelled``, and is counted apart. ``total_count`` is what was
    ATTEMPTED; a mixed batch declares no single type (``"batch"``), so the
    renderer names each row by its own.

    Args:
        draft_action_result: Batch result with {"action": "confirm_batch", "batch": [...]}
        config: RunnableConfig (thread plumbing); ToolDependencies come from the run context
        run_id: Run ID for logging
        user_language: User's language for localized messages

    Returns:
        DraftExecutionResult with batch execution outcome
    """
    user_language = resolve_language(user_language)
    batch = draft_action_result.get("batch", [])
    if not batch:
        return DraftExecutionResult(
            success=False,
            draft_id="batch",
            draft_type="batch",
            action=DraftAction.CONFIRM_BATCH.value,
            error="Empty batch",
            user_language=user_language,
        )

    logger.info(
        "draft_executor_batch_started",
        run_id=run_id,
        batch_size=len(batch),
        draft_types=[d.get("draft_type") for d in batch],
    )

    results: list[dict[str, Any]] = []

    for i, single_draft in enumerate(batch):
        if single_draft.get("action") == DraftAction.CANCEL.value:
            await _release_refused(single_draft)
            registry_drafts_executed_total.labels(
                draft_type=single_draft.get("draft_type", "unknown"), outcome="cancelled"
            ).inc()
            results.append(
                {
                    "status": "cancelled",
                    "draft_id": single_draft.get("draft_id", "unknown"),
                    "draft_type": single_draft.get("draft_type", "unknown"),
                    "data": {"_draft_content": single_draft.get("draft_content", {}) or {}},
                    "message": "",
                }
            )
            continue
        try:
            single_result = _approved(
                await _execute_confirmed_draft(single_draft, config, run_id, user_language),
                single_draft,
            )
            results.append(single_result.to_agent_result())
        except Exception as e:
            logger.error(
                "draft_executor_batch_item_failed",
                run_id=run_id,
                batch_index=i,
                draft_id=single_draft.get("draft_id"),
                error_type=type(e).__name__,
            )
            results.append(
                {
                    "status": "error",
                    "draft_id": single_draft.get("draft_id", "unknown"),
                    "draft_type": single_draft.get("draft_type", "unknown"),
                    "message": get_draft_error_message(user_language),
                }
            )

    counts = count_draft_results(results)
    logger.info(
        "draft_executor_batch_completed",
        run_id=run_id,
        batch_size=len(batch),
        success_count=counts.succeeded,
        error_count=counts.failed,
        cancelled_count=counts.cancelled,
        waiting_count=counts.waiting,
    )

    # Return composite result — typed only when every entry shares one type.
    types = {str(d.get("draft_type", "")) for d in batch}
    return DraftExecutionResult(
        success=counts.failed == 0 and counts.waiting == 0,
        draft_id="batch",
        draft_type=types.pop() if len(types) == 1 else "batch",
        action=DraftAction.CONFIRM_BATCH.value,
        result_data={
            "batch_results": results,
            "success_count": counts.succeeded,
            "error_count": counts.failed,
            "cancelled_count": counts.cancelled,
            "total_count": len(batch) - counts.cancelled,
            **({"waiting_count": counts.waiting} if counts.waiting else {}),
        },
        user_language=user_language,
    )


__all__ = [
    "execute_draft_if_confirmed",
    "DraftExecutionResult",
    "register_executor",
]
