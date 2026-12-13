"""What the browser agent's model last read of each tab, so an action can show only what changed.

Measured on real pages (2026-12-06): an input changes 0.25 to 10 % of a page, so an action
answered with the whole view repeats what the model just read. After an action the agent reads
the lines that changed on the document it last saw whole; a new document (its references take a
new prefix), a new task (its model has read nothing yet) or a change that rewrote most of the
page gives the whole view. Earlier views stay in the model's history: nothing is withdrawn.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from src.core.config import settings
from src.infrastructure.browser.page_view import document_key, view_changes

if TYPE_CHECKING:
    from playwright.async_api import Page


class ViewMemory:
    """The last whole view of each tab the current task's model read, with its document."""

    def __init__(self) -> None:
        self._seen: dict[Page, tuple[str, str]] = {}

    def forget(self, page: Page | None = None) -> None:
        """Forget one tab (it closed), or every tab (a new task's model has read nothing)."""
        if page is None:
            self._seen.clear()
        else:
            self._seen.pop(page, None)

    async def read(self, page: Page, view: str, *, after_action: bool) -> tuple[str, bool]:
        """What the agent reads of a whole view: the view, or what changed on its document.

        The view becomes the tab's base either way. Changes are given only after an action,
        on the document the agent last saw whole, and when they are not the page itself.

        Args:
            page: The tab.
            view: Its whole view now.
            after_action: Whether an action of the agent led to this view.

        Returns:
            The text to show, and whether it holds only the changes.
        """
        key = document_key(view)
        base = self._seen.get(page)
        self._seen[page] = (key, view)
        if not after_action or base is None or base[0] != key:
            return view, False
        changed = await asyncio.to_thread(
            view_changes, base[1], view, settings.browser_view_changes_max_share
        )
        return (view, False) if changed is None else (changed, True)


__all__ = ["ViewMemory"]
