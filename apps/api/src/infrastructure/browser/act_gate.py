"""How a session's acts answer to the person (ADR-059 amendments (g) and (k)).

Before an act happens the session reads the form it would send (``commitments.read_form``)
and asks what the context carries of the person (``stakes.ContextStakes``): an act that
carries something of them is held for their confirmation, every other one runs. What is typed
into a page is remembered when it reaches or names someone — a script may send it without any
form — and a payment card's number is never typed, whatever the field says of itself. The
acts a task held keep their page as their cards show it: nothing else acts on it.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any, Protocol

from src.infrastructure.browser.bounds import bounded
from src.infrastructure.browser.commitments import (
    Commitment,
    commitment_of,
    fingerprint_of,
    frame_of,
    held_commitment,
    read_form,
)
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.stakes import declares_identity, is_card_number

if TYPE_CHECKING:
    from playwright.async_api import ElementHandle, Frame, Locator, Page

    from src.infrastructure.browser.form_fields import FieldRead
    from src.infrastructure.browser.post_net import HeldSend, PostNet
    from src.infrastructure.browser.security import ContextNetworkGuard
    from src.infrastructure.browser.sign_in import SignInAsked

#: How deep the focus is looked for through nested frames (a page nests a few at most).
_FOCUS_FRAME_DEPTH = 8


class _Host(Protocol):
    """What a session offers the gate: its page, its guard, the acts its task held."""

    commitments: list[tuple[str | None, Commitment]]
    handed_over: str | None
    sign_in_asked: SignInAsked | None
    awaiting_until: float
    awaiting_run: str | None
    last_activity: float
    _guard: ContextNetworkGuard
    _acted_in: Frame | None

    def _open_page(self) -> Page: ...

    async def _ref_locator(self, page: Page, raw_ref: str) -> Locator: ...

    async def _act_target(self, page: Page, ref: str | None) -> Locator | ElementHandle | None: ...

    async def _read_act(
        self, ref: str | None, *, enter: bool
    ) -> tuple[Page, dict[str, Any] | None]: ...


class ActGate:
    """How a session reads its acts before they happen, and what it keeps of the person."""

    @property
    def quiet_since(self: _Host) -> float:
        """When it last did something; an act waiting for its person counts until it expires."""
        return max(self.last_activity, self.awaiting_until)

    def await_person(self: _Host, seconds: float, *, asked_by: str | None = None) -> None:
        """Keep the page for the person's answer, ``seconds`` at most (0: they answered).

        Args:
            seconds: How long the page waits at most.
            asked_by: The run whose task asked the person as it ended — an act it held
                for their confirmation, the page it handed to them: a task of that same
                run does not start on this page before the answer
                (:meth:`awaits_an_answer_of`). None for any other wait — the person
                driving the page themself.
        """
        self.awaiting_until = time.monotonic() + seconds if seconds > 0 else 0.0
        self.awaiting_run = asked_by if seconds > 0 else None

    def awaits_an_answer_of(self: _Host, run_id: str | None) -> bool:
        """Whether what a task of this run asked the person still awaits their answer.

        The act it held stands on this page as the person is shown it, the page it handed
        them is theirs: another task of the same run — the next item of a lot, a step the
        plan did not order — would drive it elsewhere, and the act they then confirm would
        no longer be there to send. A task of ANOTHER run finds nothing waiting: a new
        request abandons the card of the last.

        Args:
            run_id: The run of the task about to start; None when it names none.
        """
        return (
            bool(run_id) and self.awaiting_run == run_id and time.monotonic() < self.awaiting_until
        )

    @property
    def posts(self: _Host) -> PostNet:
        """The context's post net, and with it what the context carries of the person."""
        return self._guard.posts

    async def grant_account(self: _Host, url: str) -> None:
        """From now on the context acts under the person's account on ``url``'s site.

        Args:
            url: An address of the site: where a sign-in they kept was loaded, where a
                contact of theirs was sent, where one of their own records sent the task.
        """
        await self._guard.posts.stakes.grant_account(url)

    async def commitment(self: _Host, ref: str | None, *, enter: bool) -> Commitment | None:
        """What acting on ``ref`` (the focused element when None) would commit, read before it.

        Args:
            ref: The control to click, or the field Enter would be pressed in.
            enter: Whether the act is Enter rather than a click.

        Returns:
            The commitment when the form it sends carries something of the person; None
            when it sends no form, or one that carries nothing of them.
        """
        page, facts = await self._read_act(ref, enter=enter)
        if facts is None:
            return None
        reasons = self._guard.posts.stakes.of_form(facts, page.url)
        return commitment_of(page.url, facts, enter=enter, reasons=reasons) if reasons else None

    async def form_fingerprint(self: _Host, ref: str | None, *, enter: bool) -> str | None:
        """The fingerprint of the form acting on ``ref`` would send now; None when it sends none.

        What a confirmed act is compared with: the page, the form, its values and its control
        as they stand, whatever the form carries.
        """
        page, facts = await self._read_act(ref, enter=enter)
        return fingerprint_of(page.url, facts) if facts is not None else None

    async def _read_act(
        self: _Host, ref: str | None, *, enter: bool
    ) -> tuple[Page, dict[str, Any] | None]:
        """The page, and the form an act on ``ref`` would send (None when it sends none)."""
        page = self._open_page()
        target = await self._act_target(page, ref)
        facts = await bounded(read_form(target, enter=enter)) if target is not None else None
        return page, facts

    async def reread(self: _Host, ref: str | None, *, enter: bool, held: HeldSend) -> Commitment:
        """What an act the net held shows now: built when it is held, read again to replay it."""
        page = self._open_page()
        target = await self._act_target(page, ref)
        return await bounded(held_commitment(target, page.url, held, enter=enter))

    def _refuse_while_held(self: _Host) -> None:
        """A page that waits for the person is acted on no more by the task.

        An act the task held keeps its page as the card shows it, and so does a sign-in it
        asked LIA to make (ADR-419); a page handed to the person is theirs until they give it
        back (ADR-403).
        """
        if self.commitments or self.sign_in_asked is not None:
            raise BrowserRefusal(BrowserRefusalReason.COMMITMENT_PENDING)
        if self.handed_over is not None:
            raise BrowserRefusal(BrowserRefusalReason.HANDED_OVER)

    async def _act_target(
        self: _Host, page: Page, ref: str | None
    ) -> Locator | ElementHandle | None:
        """The element an act works on: ``ref``'s, or the focused one for a key.

        The focus is followed into the frames that hold it: a booking widget's field is the
        widget's, in its own frame.
        """
        if ref is not None:
            return await self._ref_locator(page, ref)
        frame = page.main_frame
        focused: ElementHandle | None = None
        for _depth in range(_FOCUS_FRAME_DEPTH):
            focused = (await frame.evaluate_handle("document.activeElement")).as_element()
            inner = await focused.content_frame() if focused is not None else None
            if inner is None:
                break
            frame = inner
        return focused

    async def _begin_act(
        self: _Host,
        page: Page,
        target: Locator | ElementHandle | None,
        *,
        confirmed: bool = False,
    ) -> None:
        """An act is about to run on ``target``: what its documents send answers to it.

        Args:
            page: The page acted on.
            target: The element; None to act where the previous act did (a dialog answered
                goes on with the act that opened it).
            confirmed: Whether it is the act the person confirmed.
        """
        if target is not None:
            self._acted_in = await bounded(frame_of(target))
        self._guard.begin_act(self._acted_in, page.url, confirmed=confirmed)

    def _typing(self: _Host, field: FieldRead, value: str, page_url: str) -> None:
        """Whether ``value`` may be typed into ``field``; what reaches someone is remembered.

        Args:
            field: The field as the page states it.
            value: What would be typed, sanitized.
            page_url: The page's address.

        Raises:
            BrowserRefusal: ``SECRET_FIELD`` for a field that takes a secret, ``SECRET_VALUE``
                for a payment card's number in any other.
        """
        if field.kind == "secret":
            raise BrowserRefusal(BrowserRefusalReason.SECRET_FIELD)
        if field.kind != "text":
            return
        if is_card_number(value):
            raise BrowserRefusal(BrowserRefusalReason.SECRET_VALUE)
        self._guard.posts.stakes.typed(
            field.name,
            value,
            identifying=declares_identity(field.input_type, field.autocomplete),
            page_url=page_url,
        )


__all__ = ["ActGate"]
