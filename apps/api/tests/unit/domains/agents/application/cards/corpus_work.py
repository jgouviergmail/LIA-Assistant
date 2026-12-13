"""The discussions and Workboard drafts no test records, through the production schemas (ADR-410).

An item of the proactive discussions' context set aside or allowed again, a
purge of chosen items, a rebuild of a context that holds some, sources newly
allowed: their sides written as ``discussion_commands.prepare_discussion_action``
writes them — the snapshot it reads before, the command itself after — sealed by
the factory.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final
from uuid import UUID, uuid4

from pydantic import BaseModel, JsonValue, TypeAdapter

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.discussion_schemas import (
    DiscussionPreferencesIntent,
    DiscussionPurgeIntent,
    DiscussionPurgeSelection,
    DiscussionRebuildIntent,
    DiscussionUseIntent,
    DiscussionUseSelection,
)
from src.domains.agents.application.discussion_specs import DISCUSSION_SPECS
from src.domains.proactive_discussions.write_schemas import DiscussionPolicyPatch
from tests.unit.domains.agents.application.cards.drafts import prepared, recorded

__all__ = [
    "CONTEXT_ITEM",
    "context_item_use",
    "context_purge_of",
    "context_rebuild_of",
    "discussion_settings",
    "discussion_sources",
]

#: The item a use draft names, and what it summarises.
CONTEXT_ITEM = UUID("6f1d2a8e-3b4c-4d5e-8f90-1a2b3c4d5e6f")
SUMMARY = "Prépare un semi-marathon en avril."
#: A JSON object, as a draft side is stored.
_JSON_OBJECT: Final = TypeAdapter(dict[str, JsonValue])


def context_item_use(usable: bool) -> dict[str, object]:
    """An item of the discussions' context set aside (``usable=False``) or allowed again."""
    intent = DiscussionUseIntent(
        discussion_context_use=DiscussionUseSelection(item_id=CONTEXT_ITEM, usable=usable)
    )
    before = {
        "discussion_context_use": {
            "epoch": 0,
            "generation": 2,
            "count": 7,
            "item_id": str(CONTEXT_ITEM),
            "revision": 1,
            "currently_usable": not usable,
            "summary": SUMMARY,
        }
    }
    return _discussion("discussion_context.use", intent, before)


def context_purge_of(*summaries: str) -> dict[str, object]:
    """A purge of the named items of the context, with what depends on them."""
    selection = tuple(uuid4() for _ in summaries)
    intent = DiscussionPurgeIntent(
        discussion_context_purge=DiscussionPurgeSelection(selection=selection)
    )
    before = {
        "discussion_context_purge": {
            "epoch": 0,
            "generation": 2,
            "count": len(summaries),
            "affected_count": len(summaries) + 1,
            "selection": [str(key) for key in selection],
            "summaries": list(summaries),
        }
    }
    return _discussion("discussion_context.purge", intent, before)


def context_rebuild_of(count: int) -> dict[str, object]:
    """A rebuild of a context holding ``count`` items."""
    intent = DiscussionRebuildIntent(discussion_context_rebuild=True)
    before = {"discussion_context_rebuild": {"count": count, "epoch": 0, "generation": 2}}
    return _discussion("discussion_context.rebuild", intent, before)


def discussion_sources(sources: tuple[str, ...], topics: tuple[str, ...]) -> dict[str, object]:
    """The data and the sensitive topics the discussions may use, newly chosen."""
    return discussion_settings({"sources": sources, "sensitive_topics": topics})


def discussion_settings(changes: Mapping[str, object]) -> dict[str, object]:
    """A sparse change of the discussion settings, over the recorded ones."""
    patch = DiscussionPolicyPatch.model_validate(dict(changes))
    intent = DiscussionPreferencesIntent(discussion_preferences=patch)
    held = recorded("proactive_discussions.update")["before"]
    return _discussion("proactive_discussions.update", intent, held)


def _discussion(operation: str, intent: BaseModel, before: object) -> dict[str, object]:
    """A discussion command as the preparation writes it: the snapshot, then the command."""
    held = _JSON_OBJECT.validate_python(before)
    after = _JSON_OBJECT.validate_python(intent.model_dump(mode="json", exclude_unset=True))
    return prepared(build_action_content(uuid4(), DISCUSSION_SPECS[operation], intent, held, after))
