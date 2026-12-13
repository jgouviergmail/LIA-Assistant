"""The live view's relay: one person's WebSocket to one waiting page (ADR-403).

Served by whichever worker the connection reaches: the browser session is acquired there, and
the page another worker held is adopted with everything on it (ADR-059 amendment (i)). While
the person drives, the session's task lock is held: no browser task acts under their hands.

Frames go out as Chromium draws them, dialogs as the page opens them; commands come in, each
validated by the live view, at most ``BROWSER_TAKEOVER_COMMANDS_PER_SECOND``. Nothing the person
sends is logged: the end of a view is logged by its outcome and its number of commands alone.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Literal
from uuid import UUID

import structlog
from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.core.constants import (
    BROWSER_TAKEOVER_COMMANDS_PER_SECOND,
    BROWSER_TAKEOVER_FRAME_MAX_WIDTH,
)
from src.domains.agents.browser import site_sessions
from src.infrastructure.async_utils import cancel_and_wait
from src.infrastructure.browser.errors import BrowserRefusal
from src.infrastructure.browser.takeover import Frame, InvalidCommand, LiveView

if TYPE_CHECKING:
    from src.domains.agents.browser.takeover import TakeoverRequest
    from src.infrastructure.browser.session import BrowserSession

logger = structlog.get_logger(__name__)

#: How a live view ended: let go (done, cancelled), timed out, the connection dropped (the
#: request still waits: the person may open it again), a task held the page, or no page.
LiveOutcome = Literal["done", "cancelled", "expired", "left", "busy", "lost"]
#: Why one command was refused (said, never fatal): too fast or not JSON, not a command the
#: live view runs, or the page refused it.
LiveRefusal = Literal["too_fast_or_malformed", "invalid_command", "page_refused"]


class LiveFrameMessage(BaseModel):
    """One picture of the page, as the live view's client draws it.

    The client reads every message of the socket with a strict object
    (`apps/web/src/lib/browser-takeover.ts`), held to these models by
    `test_web_strict_objects_guard.py` (ADR-411).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["frame"] = Field(default="frame", description="The message's kind.")
    data: str = Field(description="The JPEG picture, base64-encoded.")
    width: int = Field(description="The viewport it shows, in CSS pixels.")
    height: int = Field(description="The viewport it shows, in CSS pixels.")

    @classmethod
    def of(cls, frame: Frame) -> LiveFrameMessage:
        """The message a frame Chromium drew is sent as."""
        return cls(
            data=base64.b64encode(frame.jpeg).decode("ascii"),
            width=frame.width,
            height=frame.height,
        )


class LiveDialogMessage(BaseModel):
    """A dialog the page opened, its text shown to the person."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["dialog"] = Field(default="dialog", description="The message's kind.")
    message: str = Field(description="The dialog's text.")


class LiveRefusedMessage(BaseModel):
    """A command the live view did not run, and why."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["refused"] = Field(default="refused", description="The message's kind.")
    code: LiveRefusal = Field(description="Why the command was refused.")


class LiveEndedMessage(BaseModel):
    """The live view's last message: how it ended."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["ended"] = Field(default="ended", description="The message's kind.")
    outcome: LiveOutcome = Field(description="How the view ended.")


async def _send(websocket: WebSocket, message: BaseModel) -> None:
    """Send one message as the client reads it."""
    await websocket.send_json(message.model_dump(mode="json"))


#: How long a stopping sender is given to end.
_SENDER_STOP_SECONDS = 2.0


async def serve_live_view(websocket: WebSocket, request: TakeoverRequest) -> LiveOutcome:
    """Give the person the wheel of the page ``request`` names, until they let go.

    Args:
        websocket: The accepted connection of the request's owner.
        request: The waiting page.

    Returns:
        How the view ended.
    """
    from src.infrastructure.browser.pool import get_browser_pool

    pool = await get_browser_pool()
    scope = BrowserScope(UUID(request.user_id), UUID(request.runtime_id))
    try:
        session = await pool.acquire_session(scope)
    except BrowserRefusal:
        return "lost"
    if session.task_lock.locked():
        return "busy"
    async with session.task_lock:
        outcome, keep = await _drive(websocket, session, request)
        if outcome == "done" and keep and session.page is not None:
            await site_sessions.keep(UUID(request.user_id), session.context, session.page.url)
        # Given back, the page waits for the answer to reach the task that handed it (the
        # person's card sends it at once, and its executor ends the wait); a dropped view
        # waits for its person to come back; an ended one waits for nobody.
        waiting = outcome in ("done", "left")
        session.await_person(settings.browser_takeover_seconds if waiting else 0)
    return outcome


async def _drive(
    websocket: WebSocket, session: BrowserSession, request: TakeoverRequest
) -> tuple[LiveOutcome, bool]:
    """Relay the view and the commands; the ending, and whether the person keeps their sign-in."""
    try:
        async with (
            asyncio.timeout(request.seconds_left()),
            LiveView(session, max_width=BROWSER_TAKEOVER_FRAME_MAX_WIDTH) as live,
        ):
            senders = [
                asyncio.create_task(_send_frames(websocket, live)),
                asyncio.create_task(_send_dialogs(websocket, live)),
            ]
            try:
                return await _receive(websocket, live)
            finally:
                for sender in senders:
                    await cancel_and_wait(sender, timeout_seconds=_SENDER_STOP_SECONDS)
                logger.info("browser_takeover_commands", count=live.commands)
    except TimeoutError:
        return "expired", False
    except WebSocketDisconnect:
        return "left", False
    except InvalidCommand:  # no page left to show
        return "lost", False


async def _send_frames(websocket: WebSocket, live: LiveView) -> None:
    while True:
        frame = await live.next_frame()
        await _send(websocket, LiveFrameMessage.of(frame))


async def _send_dialogs(websocket: WebSocket, live: LiveView) -> None:
    while True:
        message = await live.next_dialog()
        await _send(websocket, LiveDialogMessage(message=message))


def _parsed(event: Mapping[str, object]) -> object:
    """A command as the client sent it: JSON text, else nothing the view runs.

    Raises:
        WebSocketDisconnect: The client went away.
    """
    if event.get("type") == "websocket.disconnect":
        code = event.get("code")
        raise WebSocketDisconnect(code=code if isinstance(code, int) else 1000)
    text = event.get("text")
    if not isinstance(text, str):
        return None  # a binary frame: the live view speaks JSON text only
    try:
        return json.loads(text)
    except ValueError:
        return None


async def _receive(websocket: WebSocket, live: LiveView) -> tuple[LiveOutcome, bool]:
    """Run the person's commands until they let go."""
    from playwright.async_api import Error as PlaywrightError

    loop = asyncio.get_running_loop()
    window, count = loop.time(), 0
    while True:
        message = _parsed(await websocket.receive())
        if live.moved:
            return "lost", False  # another worker took the page over (a turn began)
        now = loop.time()
        window, count = (now, 0) if now - window >= 1.0 else (window, count)
        count += 1
        if count > BROWSER_TAKEOVER_COMMANDS_PER_SECOND or not isinstance(message, dict):
            await _send(websocket, LiveRefusedMessage(code="too_fast_or_malformed"))
            continue
        try:
            ending = await live.run(message)
        except InvalidCommand:
            await _send(websocket, LiveRefusedMessage(code="invalid_command"))
            continue
        except (BrowserRefusal, PlaywrightError) as exc:
            # The page refused it (no dialog waits, a tab closed under the tap): said, not fatal.
            logger.debug("browser_takeover_command_failed", error_type=type(exc).__name__)
            await _send(websocket, LiveRefusedMessage(code="page_refused"))
            continue
        if ending is not None:
            return ending, message.get("keep") is True


__all__ = [
    "LiveDialogMessage",
    "LiveEndedMessage",
    "LiveFrameMessage",
    "LiveOutcome",
    "LiveRefusedMessage",
    "LiveRefusal",
    "serve_live_view",
]
