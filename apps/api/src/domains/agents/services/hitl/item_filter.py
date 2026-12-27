"""
Item Filter Service - Filters items based on user exclusion criteria.

This service handles the EDIT action in for_each_confirmation HITL flow.
When user asks to exclude specific items (e.g., "drop the emails from Guy Savoy"),
this service:
1. Takes the item previews
2. Takes the user's exclusion criteria
3. Uses LLM to determine which items match the criteria
4. Returns indices of items to KEEP (not matching criteria)

Architecture:
    OrchestrationService detects EDIT intent via HitlResponseClassifier
    → task_orchestrator_node calls ItemFilterService.filter()
    → LLM determines which items match exclusion criteria
    → Filtered items used in re-interrupt() for user validation

Generic Design:
    - Domain-agnostic: works with any item type (email, contact, event, task, file)
    - Uses item previews which contain key fields for each domain
    - LLM makes semantic matching decisions (handles typos, synonyms, partial matches)

Created: 2026-01-30
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import structlog

from src.domains.agents.context.runtime_context import runtime_owner_identity
from src.domains.agents.prompts import load_prompt
from src.infrastructure.llm.answer_text import parsable_text
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.instrumentation import create_instrumented_config
from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata
from src.infrastructure.observability.log_facts import log_unreadable_text
from src.infrastructure.owner_identity import owner_identity_block

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

logger = structlog.get_logger(__name__)


class ItemFilterService:
    """
    Service for filtering items based on user exclusion criteria.

    Uses LLM to semantically match items against user criteria,
    handling typos, partial matches, and synonyms.

    Example:
        >>> service = ItemFilterService()
        >>> items_to_keep = await service.filter(
        ...     item_previews=[
        ...         {"subject": "Newsletter Carrefour", "from": "news@carrefour.fr"},
        ...         {"subject": "Meeting tomorrow", "from": "guy.savoy@restaurant.com"},
        ...         {"subject": "Invoice", "from": "billing@company.com"},
        ...     ],
        ...     exclude_criteria="Guy Savoy",
        ... )
        >>> print(items_to_keep)
        [0, 2]  # Indices of items NOT matching "Guy Savoy"
    """

    def __init__(self) -> None:
        """Initialize the service with LLM."""
        # Use low temperature for deterministic matching
        self.llm = get_llm(
            llm_type="hitl_classifier",  # Reuse classifier LLM config
            config_override={"temperature": 0.0},  # Deterministic for filtering
        )

    async def filter(
        self,
        item_previews: list[dict[str, Any]],
        exclude_criteria: str,
        run_id: str | None = None,
        config: RunnableConfig | None = None,
    ) -> list[int]:
        """
        Filter items based on exclusion criteria.

        Args:
            item_previews: List of item preview dicts with key fields
            exclude_criteria: User's criteria for items to EXCLUDE, in any language
            run_id: Optional run ID for logging
            config: The turn's RunnableConfig, when the caller runs in one: it carries the
                tracking callback, and a fresh config drops it — the spend then reaches no
                ledger (ADR-272).

        Returns:
            List of indices of items to KEEP (not matching criteria)

        Raises:
            Exception: If LLM invocation fails
        """
        if not item_previews:
            return []

        if not exclude_criteria.strip():
            # No criteria - keep all items
            return list(range(len(item_previews)))

        from src.domains.agents.services.hitl.jev_item_filter import (
            compare_with_filter,
            try_filter_items,
        )

        native_indices, unapplied = await try_filter_items(item_previews, exclude_criteria, run_id)
        if native_indices is not None:
            return native_indices

        logger.info(
            "item_filter_started",
            run_id=run_id,
            item_count=len(item_previews),
            exclude_criteria_length=len(exclude_criteria),
        )

        # Build the prompt
        prompt = self._build_filter_prompt(
            item_previews=item_previews,
            exclude_criteria=exclude_criteria,
        )

        # The turn's config when there is one (its tracker bills the call);
        # otherwise an instrumented one of its own.
        if config is None:
            config = create_instrumented_config(
                llm_type="item_filter",
                tags=["hitl", "item_filter", "for_each"],
                metadata={
                    "item_count": len(item_previews),
                    "criteria_length": len(exclude_criteria),
                    "run_id": run_id,
                },
            )
        config = enrich_config_with_node_metadata(config, "item_filter")

        try:
            # Call LLM
            result = await self.llm.ainvoke(prompt, config=config)
            content = parsable_text(result)

            # Parse the response. An answer naming no readable position keeps every
            # item for the next human confirmation: a safeguard, and no verdict to compare.
            excluded = self._parse_filter_response(content, len(item_previews))
            compare_with_filter(unapplied, excluded)
            indices_to_exclude = excluded or []

            # Return indices to KEEP (inverse of exclude)
            indices_to_keep = [i for i in range(len(item_previews)) if i not in indices_to_exclude]

            logger.info(
                "item_filter_completed",
                run_id=run_id,
                total_items=len(item_previews),
                excluded_count=len(indices_to_exclude),
                kept_count=len(indices_to_keep),
                excluded_indices=indices_to_exclude,
            )

            return indices_to_keep

        except Exception as e:
            logger.error(
                "item_filter_error",
                run_id=run_id,
                error=str(e),
                error_type=type(e).__name__,
            )
            raise

    def _build_filter_prompt(
        self,
        item_previews: list[dict[str, Any]],
        exclude_criteria: str,
    ) -> str:
        """Build prompt for item filtering."""
        # Format items as numbered list
        items_text = []
        for i, preview in enumerate(item_previews):
            # Build readable preview from fields
            preview_parts = []
            for key, value in preview.items():
                if value is not None:
                    str_value = str(value)
                    if len(str_value) > 50:
                        str_value = str_value[:47] + "..."
                    preview_parts.append(f"{key}: {str_value}")
            item_text = " | ".join(preview_parts) if preview_parts else "(empty)"
            items_text.append(f"{i}. {item_text}")

        items_list = "\n".join(items_text)

        # The whole system prompt is the versioned ``hitl_item_filter_prompt``;
        # values are never parsed by str.format, so criteria may contain braces.
        return load_prompt("hitl_item_filter_prompt").format(
            owner_identity=owner_identity_block(runtime_owner_identity()),
            exclude_criteria=exclude_criteria,
            items_list=items_list,
        )

    def _parse_filter_response(self, response: str, max_index: int) -> list[int] | None:
        """Parse the model's answer into the positions to exclude.

        Args:
            response: The model's raw answer.
            max_index: How many items were listed.

        Returns:
            The positions to exclude, possibly none. ``None`` when the answer names no
            readable position at all — not a list, or a list holding none — so the caller
            keeps every item without reading that as « nothing matches ».
        """
        # Clean response
        content = response.strip()

        # Remove markdown code blocks if present
        if content.startswith("```json"):
            content = content[7:]
        elif content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()

        try:
            indices = json.loads(content)

            # Validate it's a list of integers within range
            if not isinstance(indices, list):
                log_unreadable_text(
                    logger,
                    "item_filter_response_not_list",
                    content,
                    parsed_type=type(indices).__name__,
                )
                return None

            valid_indices = []
            for idx in indices:
                if type(idx) is int and 0 <= idx < max_index:
                    valid_indices.append(idx)
                else:
                    logger.warning(
                        "item_filter_invalid_index",
                        index_type=type(idx).__name__,
                        max_index=max_index,
                    )

            return valid_indices if valid_indices or not indices else None

        except json.JSONDecodeError as e:
            log_unreadable_text(
                logger, "item_filter_json_parse_error", content, level="error", error=str(e)
            )
            # A narrative can mention items to KEEP as well as to exclude.
            # Never interpret its incidental numbers as permission to narrow
            # the list. Keep every item for the next human confirmation.
            return None


# Singleton pattern for reuse
_item_filter_service: ItemFilterService | None = None


def get_item_filter_service() -> ItemFilterService:
    """Get singleton ItemFilterService instance."""
    global _item_filter_service
    if _item_filter_service is None:
        _item_filter_service = ItemFilterService()
    return _item_filter_service
