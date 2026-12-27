"""A document run the way the chat frames it, with every control pressed (ADR-370).

A page LIA wrote is shown in a sandboxed frame, under a policy, behind a runtime that
tells the host its failures (``interactive_pages.document``). Before it is shown it is run
HERE the same way: a host document holds the same frame (``sandbox="allow-scripts
allow-forms"``, the composed document as its ``srcdoc``) and hears what the chat's own
bridge hears (``usePageFrameBridge``): a failure, a refusal of the policy. Nothing of the
run is a twin of the chat: the frame's document is the one the chat receives.

The browser only presses and renders. Each control is pressed, each view's RENDERED text
(``innerText``: what a person reads, never a hidden panel) is handed to the caller, who
says when it has seen all it looks for (``saw``); comparing is the caller's, in Python.
When it has not, each control is tried as the context of the others (a tab, then a line of
that tab). A control that keeps showing something new is pressed again (a next page).

An exploration that had to stop before its end says so (``settled``): what it did not see
is unknown, never « missing ». A control that freezes the page or leaves it ends the run.
Everything read from the page is bounded: the presses, the text of one view, the text of a
whole run, the time of every call into it.

Measured on the dev stack (2026-12-24, Chromium 156): 0.45 to 1 s a page, its context
included; 50 documents of 60 records (437 KB) explored in 0.5 s, 50 views.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Final, Protocol

from src.core.constants import (
    INTERACTIVE_PAGE_RUN_MAX_CHARS,
    INTERACTIVE_PAGE_RUN_MAX_PRESSES,
    INTERACTIVE_PAGE_RUN_MAX_REPEATS,
    INTERACTIVE_PAGE_RUN_MAX_VIEW_CHARS,
    INTERACTIVE_PAGE_RUN_PRESS_PAUSE_MS,
)

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Frame, JSHandle, Page, Request

#: What a caller says of one view's rendered text: whether it has now seen all it looks for.
type Saw = Callable[[str], Awaitable[bool]]

#: The host document: the chat's frame, and what the chat's bridge accepts of a page (a
#: sandboxed frame has no origin; this frame and no other).
_HOST: Final = (
    '<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0">'
    "<script>window.__heard={faults:0,blocked:[]};"
    "addEventListener('message',function(event){"
    "var frame=document.getElementById('page');"
    "if(!frame||event.origin!=='null'||event.source!==frame.contentWindow)return;"
    "var data=event.data;if(!data||data.jsonrpc!=='2.0')return;var params=data.params||{};"
    "if(data.method==='ui/notifications/error'&&typeof params.message==='string')"
    "{window.__heard.faults+=1}"
    "else if(data.method==='ui/notifications/blocked'&&typeof params.directive==='string'"
    "&&window.__heard.blocked.length<32){window.__heard.blocked.push(params.directive.slice(0,40))}"
    "});</script>"
    '<iframe id="page" sandbox="allow-scripts allow-forms" '
    'style="display:block;width:100%;height:100vh;border:0"></iframe></body></html>'
)
#: Give the frame its document and wait for it to have loaded.
_LOAD: Final = (
    "(doc) => new Promise((resolve) => {"
    "const frame = document.getElementById('page');"
    "frame.addEventListener('load', () => resolve(true), { once: true });"
    "frame.srcdoc = doc; })"
)
_HEARD: Final = "() => window.__heard"
#: What presses the controls of the framed document and renders its views. A control is
#: what the page's own contract allows (a button, a select, a checkbox, a summary) and a
#: person can reach: enabled, rendered. A view already seen is not handed back; a view
#: longer than the run reads is cut, and said cut.
_PRESSER: Final = """() => {
  const CONTROLS = 'button,[role="button"],[role="tab"],summary,select,input[type="checkbox"],input[type="radio"]';
  const seen = new Set();
  const key = (text) => {
    let hash = 2166136261;
    for (let i = 0; i < text.length; i += 1) { hash ^= text.charCodeAt(i); hash = Math.imul(hash, 16777619); }
    return text.length + ':' + (hash >>> 0);
  };
  const reachable = (el) => !el.disabled && (typeof el.checkVisibility !== 'function' || el.checkVisibility());
  const controls = () => Array.from(document.querySelectorAll(CONTROLS)).filter(reachable);
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const bag = () => ({ texts: [], chars: 0, cut: false });
  const fresh = (out, a) => {
    const all = document.body ? document.body.innerText : '';
    if (all.length > a.view) out.cut = true;
    const text = all.length > a.view ? all.slice(0, a.view) : all;
    const k = key(text);
    if (seen.has(k)) return false;
    seen.add(k);
    out.texts.push(text);
    out.chars += text.length;
    return true;
  };
  const press = async (el, out, a, until) => {
    if (el.tagName !== 'SELECT') { el.click(); await pause(a.pause); return fresh(out, a); }
    let any = false;
    for (const option of Array.from(el.options)) {
      if (performance.now() > until) { out.cut = true; break; }
      if (option.disabled) continue;
      el.value = option.value;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      await pause(a.pause);
      any = fresh(out, a) || any;
    }
    return any;
  };
  return {
    first(a) {
      const out = bag();
      fresh(out, a);
      const root = document.documentElement;
      return {
        texts: out.texts,
        cut: out.cut,
        controls: controls().length,
        wide: root.scrollWidth > root.clientWidth + 2,
        drawn: !!document.querySelector('canvas,svg,img,video,picture'),
      };
    },
    async sweep(a) {
      const out = bag();
      const until = performance.now() + a.ms;
      let pressed = 0;
      for (let i = 0; i < controls().length && !out.cut; i += 1) {
        for (let again = 0; again <= a.repeats; again += 1) {
          if (performance.now() > until || pressed >= a.presses || out.chars > a.chars) { out.cut = true; break; }
          const el = controls()[i];
          if (!el) break;
          pressed += 1;
          if (!(await press(el, out, a, until))) break;
        }
      }
      return { texts: out.texts, pressed, controls: controls().length, cut: out.cut };
    },
    async press(a) {
      const out = bag();
      const el = controls()[a.index];
      if (el) await press(el, out, a, performance.now() + a.ms);
      return { texts: out.texts, pressed: el ? 1 : 0, controls: controls().length, cut: out.cut };
    },
  };
}"""
#: How long the failures of a load or of the last press are given to reach the host.
_SETTLE_SECONDS: Final = 0.1
#: What a call into the page is given beyond its own budget before the page is held frozen.
_FROZEN_GRACE_SECONDS: Final = 2.0


class PageStuck(Exception):
    """The page stopped answering: a handler loops or waits."""


class PageLeft(Exception):
    """A control made the frame leave its document."""


@dataclass(frozen=True, slots=True)
class Swept:
    """What pressing controls showed.

    Attributes:
        texts: The rendered text of each view not seen before, in the order reached.
        pressed: How many presses were made.
        controls: How many controls the page has now.
        cut: The pressing stopped at a bound (time, presses, text) before its end, or a
            view was longer than the run reads.
    """

    texts: tuple[str, ...] = ()
    pressed: int = 0
    controls: int = 0
    cut: bool = False


@dataclass(frozen=True, slots=True)
class Exploration:
    """How far the controls of a page were explored.

    Attributes:
        controls: How many controls the page had at the end.
        pressed: How many presses were made.
        settled: Everything looked for was seen, or every control was tried as the context
            of the others: what was not seen is not shown. False when a bound, a frozen
            page or a navigation ended the exploration before that.
        stuck: A control froze the page.
        left: The frame left its document.
    """

    controls: int
    pressed: int
    settled: bool
    stuck: bool = False
    left: bool = False


@dataclass(frozen=True, slots=True)
class FramedRun:
    """What the run of a framed document found.

    Attributes:
        loaded: The frame finished loading its document.
        rendered: It showed something when it loaded: a text, or a drawing.
        overflow: It is wider than the screen it was run on.
        faults_at_load: Failures the page's runtime told while it loaded.
        faults: Failures it told in all.
        blocked: The policy's directives that refused something the page tried.
        explored: How far its controls were explored.
    """

    loaded: bool
    rendered: bool = False
    overflow: bool = False
    faults_at_load: int = 0
    faults: int = 0
    blocked: tuple[str, ...] = ()
    explored: Exploration = Exploration(controls=0, pressed=0, settled=False)


class _Pressable(Protocol):
    """What an exploration asks of a page."""

    async def sweep(self, milliseconds: int) -> Swept: ...

    async def press(self, index: int, milliseconds: int) -> Swept: ...


async def _fed(saw: Saw, texts: tuple[str, ...], done: bool) -> bool:
    """Hand views to the caller; whether it has now seen all it looks for."""
    for text in texts:
        done = await saw(text)
    return done


@dataclass(slots=True)
class _Exploring:
    """An exploration as it goes: what was pressed and read, and whether it may go on.

    Attributes:
        page: The page, as controls to press.
        saw: Told each new view's rendered text.
        deadline: When the exploration must have ended, on ``clock``.
        clock: A monotonic clock.
        done: The caller has seen all it looks for.
        cut: A bound was reached, or a view was longer than the run reads.
        pressed: Presses made so far.
        controls: Controls the page has now.
        chars: Text read so far.
    """

    page: _Pressable
    saw: Saw
    deadline: float
    clock: Callable[[], float]
    done: bool
    cut: bool
    pressed: int = 0
    controls: int = 0
    chars: int = 0

    def _left_ms(self) -> int:
        return max(0, int((self.deadline - self.clock()) * 1000))

    @property
    def over(self) -> bool:
        """Whether nothing is left to look for, or nothing more can be settled."""
        return self.done or self.cut

    @property
    def bounded(self) -> bool:
        """Whether the time, the presses or the text of a whole run are spent."""
        return (
            self.clock() >= self.deadline
            or self.pressed >= INTERACTIVE_PAGE_RUN_MAX_PRESSES
            or self.chars > INTERACTIVE_PAGE_RUN_MAX_CHARS
        )

    async def _took(self, swept: Swept) -> None:
        """Count what a call into the page did, and hand its views to the caller."""
        self.pressed += swept.pressed
        self.controls = swept.controls
        self.cut = self.cut or swept.cut
        self.chars += sum(map(len, swept.texts))
        self.done = await _fed(self.saw, swept.texts, self.done)

    async def sweep(self) -> None:
        """Press every control once, with what time is left."""
        await self._took(await self.page.sweep(self._left_ms()))

    async def press(self, index: int) -> None:
        """Press one control, with what time is left."""
        await self._took(await self.page.press(index, self._left_ms()))


async def explore(
    page: _Pressable,
    saw: Saw,
    *,
    done: bool,
    deadline: float,
    cut: bool = False,
    clock: Callable[[], float] = time.monotonic,
) -> Exploration:
    """Press the controls of a page until all is seen, every context is tried, or a bound.

    Args:
        page: The page, as controls to press.
        saw: Told each new view's rendered text; answers whether all it looks for is seen.
        done: Whether the view the page loaded with already showed all that is looked for.
            The controls are pressed once all the same: a page is held to work.
        deadline: When the exploration must have ended, on ``clock``.
        cut: Whether that first view was longer than the run reads: nothing it did not
            show is then settled.
        clock: A monotonic clock.

    Returns:
        How far the exploration went.
    """
    state = _Exploring(page, saw, deadline, clock, done, cut)
    try:
        await state.sweep()
        index = 0
        # Each control in turn as the context of the others: a tab, then a line of that tab.
        while not state.over and index < state.controls:
            if state.bounded:
                state.cut = True
                break
            await state.press(index)
            if state.over:
                break
            await state.sweep()
            index += 1
    except PageStuck:
        return Exploration(state.controls, state.pressed, settled=False, stuck=True)
    except PageLeft:
        return Exploration(state.controls, state.pressed, settled=False, left=True)
    return Exploration(state.controls, state.pressed, settled=state.done or not state.cut)


def _limits(milliseconds: int) -> dict[str, int]:
    """What bounds one call into the page."""
    return {
        "ms": milliseconds,
        "repeats": INTERACTIVE_PAGE_RUN_MAX_REPEATS,
        "presses": INTERACTIVE_PAGE_RUN_MAX_PRESSES,
        "chars": INTERACTIVE_PAGE_RUN_MAX_CHARS,
        "view": INTERACTIVE_PAGE_RUN_MAX_VIEW_CHARS,
        "pause": INTERACTIVE_PAGE_RUN_PRESS_PAUSE_MS,
    }


class _FramePresser:
    """The controls of a frame, pressed through the browser."""

    def __init__(self, presser: JSHandle, left: Callable[[], bool]) -> None:
        self._presser = presser
        self._left = left

    async def _asked(self, call: str, arguments: dict[str, int]) -> Swept:
        try:
            answer: dict[str, Any] = await asyncio.wait_for(
                self._presser.evaluate(f"(presser, a) => presser.{call}(a)", arguments),
                timeout=arguments["ms"] / 1000 + _FROZEN_GRACE_SECONDS,
            )
        except TimeoutError as frozen:
            raise PageStuck from frozen
        except Exception as gone:
            # The frame's script world is gone: it navigated away, or its page died.
            if self._left():
                raise PageLeft from gone
            raise PageStuck from gone
        return Swept(
            texts=tuple(str(text) for text in answer.get("texts", ())),
            pressed=int(answer.get("pressed", 0)),
            controls=int(answer.get("controls", 0)),
            cut=bool(answer.get("cut", False)),
        )

    async def sweep(self, milliseconds: int) -> Swept:
        """Press every control once, a control that keeps showing something new again."""
        return await self._asked("sweep", _limits(milliseconds))

    async def press(self, index: int, milliseconds: int) -> Swept:
        """Press one control."""
        return await self._asked("press", {**_limits(milliseconds), "index": index})


def _framed(page: Page) -> Frame | None:
    """The frame the host document holds."""
    frames = [frame for frame in page.frames if frame is not page.main_frame]
    return frames[0] if frames else None


async def _heard(page: Page) -> tuple[int, tuple[str, ...]] | None:
    """What the host heard of the page so far: its failures, and what the policy refused.

    None when the host does not answer within the grace a frozen page is given. A frame
    whose handler loops can freeze its host with it: a browser that runs a sandboxed frame
    in its host's process (Playwright's headless shell does) has one thread for both, and
    nothing more is heard of either.
    """
    await asyncio.sleep(_SETTLE_SECONDS)
    try:
        heard: dict[str, Any] = await asyncio.wait_for(
            page.evaluate(_HEARD), timeout=_FROZEN_GRACE_SECONDS
        )
    except TimeoutError:
        return None
    blocked = tuple(dict.fromkeys(str(name) for name in heard.get("blocked", ())))
    return int(heard.get("faults", 0)), blocked


def _first_text(view: dict[str, Any]) -> str:
    """The rendered text of the view a page loaded with."""
    texts = view.get("texts") or [""]
    return str(texts[0])


async def _loaded_frame(page: Page, document: str, seconds: float) -> Frame | None:
    """Give the host's frame its document; the frame once loaded, None when it never was."""
    await page.set_content(_HOST, wait_until="load", timeout=seconds * 1000)
    try:
        await asyncio.wait_for(page.evaluate(_LOAD, document), timeout=seconds)
    except TimeoutError:
        return None
    return _framed(page)


async def _ready_frame(page: Page, document: str, seconds: float) -> tuple[Frame, int] | None:
    """The loaded frame and the failures it told while loading; None for a stuck page.

    None when the frame never finished loading, or when it froze its host as soon as it
    loaded: nothing of it can be read then, and nothing more is claimed of it.
    """
    frame = await _loaded_frame(page, document, seconds)
    if frame is None:
        return None
    heard = await _heard(page)
    if heard is None:
        return None
    return frame, heard[0]


async def _first_view(frame: Frame) -> tuple[JSHandle, dict[str, Any]]:
    """The frame's presser and the view the page loaded with.

    Raises:
        PageStuck: The page froze before its first view could be read.
    """
    try:
        presser = await asyncio.wait_for(
            frame.evaluate_handle(_PRESSER), timeout=_FROZEN_GRACE_SECONDS
        )
        view: dict[str, Any] = await asyncio.wait_for(
            presser.evaluate("(presser, a) => presser.first(a)", _limits(0)),
            timeout=_FROZEN_GRACE_SECONDS,
        )
    except TimeoutError as frozen:
        raise PageStuck from frozen
    return presser, view


async def _heard_after(
    page: Page, explored: Exploration, faults_at_load: int
) -> tuple[Exploration, int, tuple[str, ...]]:
    """What the host heard once the presses ended: the exploration, its failures, its refusals.

    A host that froze with its frame makes the page stuck, and what the page told after its
    load was never heard: no failure of pressing is counted.
    """
    heard = await _heard(page)
    if heard is None:
        return replace(explored, settled=False, stuck=True), faults_at_load, ()
    return explored, heard[0], heard[1]


async def run_framed(
    context: BrowserContext, document: str, saw: Saw, *, seconds: float
) -> FramedRun:
    """Run a document in the frame the chat shows it in, and press its controls.

    Args:
        context: A context that reaches nothing (``PoolOfflineRuns.offline_context``).
        document: What the frame runs: the policy, the runtime, then the page
            (``interactive_pages.document.page_frame``).
        saw: Told each view's rendered text; answers whether all it looks for is seen.
        seconds: Budget of the whole run, its load included.

    Returns:
        What the run found. A frame that never finished loading is ``loaded=False``.

    Raises:
        Exception: Whatever the browser could not do, the page being no cause of it.
    """
    deadline = time.monotonic() + seconds
    navigations: list[bool] = []

    def on_request(request: Request) -> None:
        if request.resource_type == "document":
            navigations.append(True)

    page = await context.new_page()
    page.on("request", on_request)
    ready = await _ready_frame(page, document, seconds)
    if ready is None:
        return FramedRun(loaded=False)
    frame, faults_at_load = ready
    # A page that left its frame as it loaded has no document to press: what the frame
    # shows now is the browser's own error page.
    gone = FramedRun(
        loaded=True,
        rendered=True,
        faults_at_load=faults_at_load,
        faults=faults_at_load,
        explored=Exploration(controls=0, pressed=0, settled=False, left=True),
    )
    if navigations:
        return gone
    try:
        presser, view = await _first_view(frame)
    except PageStuck:
        return FramedRun(loaded=False)
    except Exception:
        if not navigations:
            raise
        return gone
    done = await _fed(saw, tuple(str(text) for text in view.get("texts", ())), False)
    explored = await explore(
        _FramePresser(presser, lambda: bool(navigations)),
        saw,
        done=done,
        deadline=deadline,
        cut=bool(view.get("cut")),
    )
    explored, faults, blocked = await _heard_after(page, explored, faults_at_load)
    if navigations and not explored.left:
        # It left between two presses, or once they were all made: nothing is settled.
        explored = replace(explored, settled=False, left=True)
    return FramedRun(
        loaded=True,
        rendered=bool(view.get("drawn")) or any(char.isalnum() for char in _first_text(view)),
        overflow=bool(view.get("wide")),
        faults_at_load=faults_at_load,
        faults=faults,
        blocked=blocked,
        explored=explored,
    )


__all__ = [
    "Exploration",
    "FramedRun",
    "PageLeft",
    "PageStuck",
    "Saw",
    "Swept",
    "explore",
    "run_framed",
]
