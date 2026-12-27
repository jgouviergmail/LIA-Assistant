"""An edit asked of a pending draft: the modifier runs once, the card comes back (ADR-132).

The EDIT branch of the draft-critique loop (``hitl_dispatch_node``), with what an edit could
not do SAID instead of hidden:

- the draft cannot hold what the edit would give (``DraftEditRefused``: too long, a text that
  reads as a secret, a result its own tool refuses, an answer the provider cut): the card
  stays as it was under the sentence of its refusal — it used to be cancelled, like an error;
- the edit changed nothing: the card stays under a sentence naming what it lets a person
  change — it used to come back without a word;
- the calendar a new event was asked to go in is none it can go in: the rest of the edit
  holds and the card says it stayed where it was — it used to be ignored in silence;
- the modifier itself failed: the card is cancelled, as before (an error is no refusal).

Each call runs the modifier ONCE and returns the state update that presents the draft again;
the next interrupt is the dispatch node's (replay-safe single pass, 2026-07).
"""

from __future__ import annotations

from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig

from src.core.i18n_hitl import HitlMessages
from src.domains.agents.constants import (
    DEFAULT_CONTACT_NAME,
    PEOPLE_API_FIELD_DISPLAY_NAME,
    PEOPLE_API_FIELD_EMAIL_ADDRESSES,
    PEOPLE_API_FIELD_NAMES,
    PEOPLE_API_FIELD_VALUE,
    REGISTRY_TYPE_CONTACT,
)
from src.domains.agents.draft_destination import settle_calendar
from src.domains.agents.drafts.disclosure import disclosed, undisclosed
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.draft_sequence import (
    STATE_KEY_DRAFT_CLARIFICATION_QUESTION,
    STATE_KEY_DRAFT_EDIT_ITERATION,
    STATE_KEY_PENDING_DRAFT_CRITIQUE,
    decision_entry,
    reviewed_as_a_lot,
    settle,
)
from src.domains.agents.nodes.draft_type_changes import (
    DRAFT_TYPE_TO_TOOL,
    PRESERVED_FIELDS_FOR_DIFF,
    UPDATABLE_DELETE_TYPES,
)
from src.domains.agents.orchestration.parallel_executor import PendingDraftInfo
from src.domains.agents.services.hitl import draft_modifier
from src.domains.agents.services.hitl.draft_edit_rules import DraftEditRefused

logger = structlog.get_logger(__name__)

STATE_KEY_REGISTRY = "registry"


async def _build_contact_context(
    state: MessagesState,
    registry_ids: list[str] | None = None,  # noqa: ARG001 - kept for API compat
) -> list[dict[str, Any]] | None:
    """
    Build contact context from registry for draft modification.

    FIX 2026-01-11: Extracts contact email addresses from the ENTIRE registry
    to enable resolution of references like "@carven" during draft modification.

    BUG FIX 2026-01-11: Previously searched only in registry_ids which only
    contained draft_id. Now searches ALL registry items to find contacts
    added by previous steps (e.g., get_contacts_tool).

    Args:
        state: Graph state containing registry
        registry_ids: DEPRECATED - kept for API compatibility but no longer used.
            The function now scans all registry items.

    Returns:
        List of contact dicts with name and emails, or None if no contacts found
    """
    registry = state.get(STATE_KEY_REGISTRY, {})
    if not registry:
        return None

    contacts: list[dict[str, Any]] = []

    # FIX: Scan ALL registry items, not just the limited registry_ids
    for reg_id, item in registry.items():
        if not item:
            continue

        # Handle both dict and RegistryItem object formats
        # FIX 2026-01-11: Use "payload" (not "data") - RegistryItem structure
        if isinstance(item, dict):
            item_type = item.get("type", "")
            payload = item.get("payload", {})
        else:
            item_type = getattr(item, "type", "")
            payload = getattr(item, "payload", {})

        # Handle RegistryItemType enum (value is uppercase: "CONTACT")
        if hasattr(item_type, "value"):
            item_type = item_type.value

        # Only process contact items (case-insensitive comparison)
        # RegistryItemType.CONTACT.value = "CONTACT", REGISTRY_TYPE_CONTACT = "contact"
        if item_type.upper() != REGISTRY_TYPE_CONTACT.upper():
            continue

        # Extract contact name using Google People API field names
        names = payload.get(PEOPLE_API_FIELD_NAMES, [])
        name = (
            names[0].get(PEOPLE_API_FIELD_DISPLAY_NAME, DEFAULT_CONTACT_NAME)
            if names
            else DEFAULT_CONTACT_NAME
        )

        # Extract all email addresses
        email_addresses = payload.get(PEOPLE_API_FIELD_EMAIL_ADDRESSES, [])
        emails = [
            e.get(PEOPLE_API_FIELD_VALUE, "")
            for e in email_addresses
            if e.get(PEOPLE_API_FIELD_VALUE)
        ]

        if emails:
            contacts.append({"name": name, "emails": emails})
            logger.debug(
                "contact_context_extracted",
                registry_id=reg_id,
                name=name,
                email_count=len(emails),
            )

    if contacts:
        logger.info(
            "contact_context_built",
            total_contacts=len(contacts),
            total_emails=sum(len(c["emails"]) for c in contacts),
            registry_size=len(registry),
        )
    else:
        logger.debug(
            "contact_context_empty",
            registry_size=len(registry),
            registry_types=[
                item.get("type") if isinstance(item, dict) else getattr(item, "type", "unknown")
                for item in registry.values()
                if item
            ],
        )

    return contacts if contacts else None


def _shown_again(
    draft: PendingDraftInfo, iteration: int, said: str | None = None
) -> dict[str, Any]:
    """The state update that presents ``draft`` again, under ``said`` when there is a word.

    The draft is persisted (and checkpointed) BEFORE the next interrupt: the edit that led
    here is never run again on a later resume.
    """
    return {
        STATE_KEY_PENDING_DRAFT_CRITIQUE: draft.model_dump(),
        STATE_KEY_DRAFT_EDIT_ITERATION: iteration,
        STATE_KEY_DRAFT_CLARIFICATION_QUESTION: said,
    }


def _type_after(draft: PendingDraftInfo, modified: dict[str, Any]) -> str:
    """The draft's type once edited: a deletion whose content changed is an update.

    The person asked a change of something about to be deleted: they want it changed, not
    deleted (``UPDATABLE_DELETE_TYPES``).
    """
    target = UPDATABLE_DELETE_TYPES.get(draft.draft_type)
    if target is None:
        return draft.draft_type
    changed_fields = [
        key
        for key in modified
        if key not in PRESERVED_FIELDS_FOR_DIFF
        and (key not in draft.draft_content or modified[key] != draft.draft_content.get(key))
    ]
    if not changed_fields:
        return draft.draft_type
    logger.info(
        "hitl_draft_type_changed_to_update",
        draft_id=draft.draft_id,
        from_type=draft.draft_type,
        to_type=target,
        changed_fields=changed_fields,
    )
    return target


async def edited(
    state: MessagesState,
    draft: PendingDraftInfo,
    instructions: str,
    *,
    user_language: str,
    config: RunnableConfig,
    iteration: int,
) -> dict[str, Any]:
    """Run the edit asked of a pending draft, once, and say what it could not do.

    Args:
        state: The graph state (its registry names the contacts an instruction may cite).
        draft: The draft on screen.
        instructions: What the person asked to change.
        user_language: The person's language.
        config: The turn's config: its tracker bills the modifier's call (ADR-272).
        iteration: The edit loop's position, 1-based, persisted with the draft.

    Returns:
        The state update: the edited draft presented again; the SAME draft under a sentence
        when the edit was refused or changed nothing; the cancellation when the modifier
        failed.
    """
    if not instructions:
        logger.warning(
            "hitl_dispatch_draft_edit_no_instructions", draft_id=draft.draft_id, iteration=iteration
        )
        return _shown_again(draft, iteration)

    logger.info(
        "hitl_dispatch_draft_modification_requested",
        draft_id=draft.draft_id,
        draft_type=draft.draft_type,
        instructions_length=len(instructions),
        iteration=iteration,
    )
    # The words alone are rewritten: a sentence a model rewrites is no longer said, and
    # the one a lived-in account signs with is put back below.
    words = undisclosed(draft.draft_type, draft.draft_content)
    # A lot is answered whole and an edit reaches its first draft alone: that one would leave
    # the others behind, in a list that names no calendar.
    destinations = [] if reviewed_as_a_lot(state) else draft.destinations
    try:
        modified = await draft_modifier.get_draft_modification_service().modify(
            original_draft=words,
            instructions=instructions,
            draft_type=draft.draft_type,
            user_language=user_language,
            run_id=draft.draft_id,
            contact_context=await _build_contact_context(state, draft.registry_ids),
            sender_name=state.get("user_display_name"),
            destinations=destinations,
            # The turn's config carries its tracker: a fresh one drops the spend.
            config=config,
        )
    except DraftEditRefused as refused:
        logger.info(
            "hitl_dispatch_draft_edit_refused",
            draft_id=draft.draft_id,
            draft_type=draft.draft_type,
            reason=refused.reason.value,
            iteration=iteration,
        )
        said = HitlMessages.get_draft_edit_refused(
            refused.reason, user_language, limit=refused.limit
        )
        return _shown_again(draft, iteration, said)
    except Exception as error:
        logger.error(
            "hitl_dispatch_draft_modification_failed",
            draft_id=draft.draft_id,
            error_type=type(error).__name__,
            iteration=iteration,
        )
        # On error, treat as cancel (what was decided before still runs)
        reason = f"Modification error: {error!s}"
        return settle(state, decision_entry(draft, "cancel", reason), drop_reason=reason)

    settled = settle_calendar(draft.draft_type, modified, destinations, user_language)
    modified = settled.content
    if modified == words:
        logger.info(
            "hitl_dispatch_draft_edit_changed_nothing",
            draft_id=draft.draft_id,
            draft_type=draft.draft_type,
            iteration=iteration,
        )
        said = settled.said or HitlMessages.get_draft_edit_changed_nothing(
            draft.draft_type, user_language
        )
        return _shown_again(draft, iteration, said)

    new_type = _type_after(draft, modified)
    logger.info(
        "hitl_dispatch_draft_modified",
        draft_id=draft.draft_id,
        draft_type=new_type,
        original_type=draft.draft_type,
        type_changed=new_type != draft.draft_type,
        modified_fields=list(modified.keys()),
        iteration=iteration,
    )
    return _shown_again(
        PendingDraftInfo(
            draft_id=draft.draft_id,
            draft_type=new_type,
            draft_content=disclosed(
                new_type,
                modified,
                user_language,
                held=words is not draft.draft_content,
            ),
            draft_summary="",
            registry_ids=draft.registry_ids,
            tool_name=DRAFT_TYPE_TO_TOOL.get(new_type, draft.tool_name),
            step_id=draft.step_id,
            destinations=draft.destinations,
            edit_notice=settled.said,
        ),
        iteration,
    )


__all__ = ["edited"]
