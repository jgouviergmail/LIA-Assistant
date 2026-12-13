"""
Pydantic models for browser automation data.

Phase: evolution F7 — Browser Control (Playwright)
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class PageSnapshot(BaseModel):
    """What the agent reads of a page: a view with element references, or its text."""

    url: str = Field(..., description="Current page URL.")
    title: str = Field(..., description="Page title.")
    content: str = Field(
        ..., description="The page view (elements with [ref=…]) or, for a reading, its text."
    )
    interactive_count: int = Field(
        default=0, description="References of actionable controls the view shows."
    )
    total_count: int = Field(
        default=0, description="References of the whole snapshot the view was built from."
    )
    hidden_lines: int = Field(default=0, description="Lines the token budget cut off the view.")
    changes_only: bool = Field(
        default=False,
        description="The content holds only the lines that changed since the agent's last "
        "view of this page (+ added, - removed); the rest is as it saw it.",
    )
    status: int | None = Field(
        default=None, description="HTTP status of the page's document when it was no success."
    )
    dialog_kind: str | None = Field(
        default=None,
        description="Kind of a dialog the page opened that blocks it until answered (alert, "
        "confirm, prompt).",
    )
    dialog_message: str | None = Field(
        default=None, description="The message of that dialog, written by the page."
    )
    waited_for_met: bool | None = Field(
        default=None,
        description="After a wait: whether what was awaited happened within the bound.",
    )
    tab_index: int = Field(default=0, description="Position of this page among the open tabs.")
    tab_count: int = Field(default=1, description="Tabs open in the session.")


class PageTab(BaseModel):
    """One open tab of the session."""

    index: int = Field(..., description="Its position, as the tab actions name it.")
    title: str = Field(..., description="Its page title.")
    url: str = Field(..., description="Its page URL.")
    current: bool = Field(..., description="Whether the agent's actions go to this tab.")


class PageMatches(BaseModel):
    """The elements and texts of a page that a search names."""

    url: str = Field(..., description="Current page URL.")
    title: str = Field(..., description="Page title.")
    matches: list[str] = Field(
        ..., description="Matching lines in page order, at most the asked count."
    )
    total: int = Field(..., description="Lines that matched in the whole page.")


class BrowserSessionInfo(BaseModel):
    """Metadata for a browser session stored in Redis for cross-worker recovery.

    The bounded registry stores this model with an independently expiring hash
    field. A follow-up on another worker transfers the session UUID and uses
    the previous URL for recovery; a PID never authorizes ownership.
    """

    session_id: str = Field(..., description="Unique session identifier.")
    user_id: str = Field(..., description="User who owns this session.")
    runtime_id: UUID | None = Field(
        default=None, description="Root runtime generation; absent only on legacy recovery records."
    )
    created_at: datetime = Field(..., description="Session creation timestamp (UTC).")
    current_url: str | None = Field(default=None, description="Last navigated URL.")
    page_title: str | None = Field(default=None, description="Last page title.")
    worker_pid: int = Field(..., description="PID of the worker process owning this session.")
    worker_id: str | None = Field(
        default=None,
        description="The owning pool's identity, asked to let the context go on a takeover.",
    )
    navigation_count: int = Field(default=0, description="Number of navigations in this session.")
