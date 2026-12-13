"""LIA signs in with a login the person kept: the server types it, as the act they confirmed.

ADR-419 (A2), amending ADR-403: the model never sees nor types a password; the SERVER types the
one the person kept — here, and nowhere else. The sign-in form is read with the browser's ONE
reading of fields (``form_fields.FIELD_HELPERS``):

- the password a site asks to sign in: its type, or ``current-password`` — never a new one (a
  sign-up), a card or a one-time code; with it, the identifier of the same form, by what it
  declares first (``username``, ``email``), else the text field before it;
- with no password on the page, the identifier step of a two-step sign-in: a field declaring a
  ``username``, in a form asking no secret — an e-mail box declaring none (a newsletter) is no
  sign-in, and nothing is typed there.

Nothing is typed unless the top page and the form's frame are the kept site — a rule the
caller passes in, this layer importing no domain — and the form sends to the same registrable
domain. The identifier and the password are typed, then Enter is pressed as the act the person
confirmed (``press_key(..., confirmed=True)``): the post net lets what it sends pass as theirs.
A two-step form is followed once. When the login keeps its site's authenticator key (A3), the
code is typed the same way into the field the next page DECLARES as a one-time code — no word
list guesses one — computed by the caller at that very moment. Nothing typed is logged, kept or
returned. The same reading answers, before any card is raised, whether a page could take the
sign-in at all (``SessionSignIn.sign_in_refusal``).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final, Protocol

from src.infrastructure.browser.bounds import action_timeout_ms, bounded
from src.infrastructure.browser.form_fields import FIELD_HELPERS
from src.infrastructure.browser.stakes import site_of

if TYPE_CHECKING:
    from playwright.async_api import Frame, Locator, Page

    from src.infrastructure.browser.models import PageSnapshot

#: How long the password step of a two-step sign-in may take to show (seconds).
_NEXT_STEP_SECONDS: Final = 10.0
#: How often the page is read again while that step is awaited (seconds).
_NEXT_STEP_POLL_SECONDS: Final = 0.25

#: A field the person could type into: shown, enabled, writable.
_USABLE: Final = """
  const usable = (e) => {
    const box = e.getBoundingClientRect();
    const style = getComputedStyle(e);
    return box.width > 0 && box.height > 0 && style.visibility !== 'hidden'
      && style.display !== 'none' && !e.disabled && !e.readOnly;
  };
"""

#: The sign-in fields of a frame — their indices among its inputs (-1: none) and where their
#: form sends — or null when it shows none.
_SIGN_IN_FIELDS: Final = "() => {" + FIELD_HELPERS + _USABLE + """
  const inputs = [...document.querySelectorAll('input')];
  const index = (e) => (e ? inputs.indexOf(e) : -1);
  const sends = (e) => (e.form ? sendsTo(e.form) : document.baseURI);
  const textual = (e) => ['text', 'email', 'tel'].includes(e.type) && !secret(e);
  const signInSecret = (e) => (e.type === 'password' || declared(e).includes('current-password'))
    && !declared(e).some((n) => n === 'new-password' || n === 'one-time-code' || n.startsWith('cc-'));
  const password = inputs.find((e) => usable(e) && signInSecret(e));
  if (password) {
    const scope = password.form ? controlsOf(password.form) : inputs;
    const candidates = scope.filter((e) => e.tagName === 'INPUT' && usable(e) && textual(e));
    const before = candidates.filter(
      (e) => e.compareDocumentPosition(password) & Node.DOCUMENT_POSITION_FOLLOWING);
    const identifier = candidates.find((e) => e.type === 'email'
      || declared(e).some((n) => n === 'username' || n === 'email')) || before[before.length - 1];
    return {password: index(password), identifier: index(identifier), action: sends(password)};
  }
  // A two-step sign-in may keep its password field hidden in the same form: only a secret it
  // SHOWS, or a new password (a sign-up), makes the form something else.
  const other = (f) => declared(f).includes('new-password') || (secret(f) && usable(f));
  const identifier = inputs.find((e) => usable(e) && textual(e)
    && declared(e).includes('username') && !(e.form && controlsOf(e.form).some(other)));
  return identifier ? {password: -1, identifier: index(identifier), action: sends(identifier)}
    : null;
}"""

#: The code field a frame shows after the password — a field DECLARED for a one-time code
#: (A3), its index among the frame's inputs and where its form sends — or null.
_CODE_FIELD: Final = "() => {" + FIELD_HELPERS + _USABLE + """
  const inputs = [...document.querySelectorAll('input')];
  const code = inputs.find((e) => usable(e) && declared(e).includes('one-time-code'));
  return code ? {code: inputs.indexOf(code), action: code.form ? sendsTo(code.form) : document.baseURI}
    : null;
}"""

#: Whether a frame still asks to sign in once the form went: a password, or a one-time code.
_STILL_ASKS: Final = "() => {" + FIELD_HELPERS + """
  return [...document.querySelectorAll('input')].some((e) => {
    const box = e.getBoundingClientRect();
    return box.width > 0 && box.height > 0 && getComputedStyle(e).visibility !== 'hidden'
      && (((e.type === 'password' || declared(e).includes('current-password'))
        && !declared(e).includes('new-password')) || declared(e).includes('one-time-code'));
  });
}"""


class SignInOutcome(StrEnum):
    """What became of a sign-in once its form was sent."""

    #: The form went, and the site shows no password nor code field any more.
    SUBMITTED = "submitted"
    #: The form went, and the site still asks: refused, or a code nobody typed.
    UNCERTAIN = "uncertain"


class SignInRefusal(StrEnum):
    """Why nothing was sent."""

    #: The page shows no sign-in form of the kept site.
    NO_FORM = "no_form"
    #: The page, the form's frame or where the form sends is not the kept site.
    ELSEWHERE = "elsewhere"
    #: After the identifier, no password field came.
    NO_PASSWORD_STEP = "no_password_step"


class SignInRefused(Exception):  # noqa: N818 — a refusal said by its reason, never a crash
    """The sign-in did not happen, said by its reason alone: no typed value travels with it."""

    def __init__(self, reason: SignInRefusal) -> None:
        self.reason = reason
        super().__init__(reason.value)


@dataclass(frozen=True, slots=True)
class SignInAsked:
    """What a task asked as it ends: LIA signs in to a site with a login the person kept.

    The session holds it beside the acts it held and the page it handed (one question per
    part); the task hands it up as the card the person confirms.

    Attributes:
        site: The site the login was kept for.
        login_id: The login, as the vault names it.
        identifier: The identifier it signs in as, which the card shows; never a password.
        standing: In a run nobody watches, the act whose standing grant answered it before
            it was asked, stamped on the draft (ADR-418); None when the person answers.
        authenticator: Whether the login keeps its site's authenticator key: the card says
            LIA also types the code, and only then is one typed (A3).
    """

    site: str
    login_id: str
    identifier: str
    standing: str | None = None
    authenticator: bool = False


@dataclass(frozen=True, slots=True)
class Credentials:
    """What is typed: in memory for the length of the act, never in a log, a view or a repr.

    Attributes:
        username: The identifier.
        password: The password.
        code: Gives the one-time code to type now, when the login keeps its site's
            authenticator key (A3); None when no code is typed.
    """

    username: str
    password: str
    code: Callable[[], Awaitable[str]] | None = None

    def __repr__(self) -> str:
        return "Credentials(<withheld>)"

    __str__ = __repr__


@dataclass(frozen=True, slots=True)
class _Fields:
    """A frame's sign-in fields, located: the password and the identifier, where it shows them."""

    password: Locator | None
    identifier: Locator | None
    action: str


class _Host(Protocol):
    """What the session offers the sign-in: its page, and its confirmed key press."""

    def _open_page(self) -> Page: ...

    async def press_key(self, key: str, *, confirmed: bool = False) -> PageSnapshot: ...


async def _fields_in(frame: Frame) -> _Fields | None:
    """The sign-in fields one frame shows, None when it shows none."""
    found: dict[str, Any] | None = await bounded(frame.evaluate(_SIGN_IN_FIELDS))
    if not found:
        return None
    inputs = frame.locator("input")
    return _Fields(
        password=inputs.nth(found["password"]) if found["password"] >= 0 else None,
        identifier=inputs.nth(found["identifier"]) if found["identifier"] >= 0 else None,
        action=str(found["action"] or ""),
    )


async def _sign_in_fields(page: Page, belongs: Callable[[str], bool]) -> _Fields | None:
    """The sign-in fields of the first frame of the kept site showing any; refused elsewhere.

    Raises:
        SignInRefused: ``ELSEWHERE`` when the form found sends to another registrable domain.
    """
    for frame in page.frames:
        if not belongs(frame.url):
            continue
        fields = await _fields_in(frame)
        if fields is None:
            continue
        if site_of(fields.action) != site_of(page.url):
            raise SignInRefused(SignInRefusal.ELSEWHERE)
        return fields
    return None


async def _form_ready(page: Page, belongs: Callable[[str], bool]) -> _Fields:
    """The kept site's sign-in fields on this page, as the act types into them.

    Raises:
        SignInRefused: ``ELSEWHERE`` when the page or its form is not the kept site, ``NO_FORM``
            when the page shows no sign-in form.
    """
    if not belongs(page.url):
        raise SignInRefused(SignInRefusal.ELSEWHERE)
    fields = await _sign_in_fields(page, belongs)
    if fields is None:
        raise SignInRefused(SignInRefusal.NO_FORM)
    return fields


async def _still_asks(page: Page, belongs: Callable[[str], bool]) -> bool:
    """Whether a frame of the kept site still asks a password or a code, once the form went.

    A question about the page after the act, never a refusal: what was sent was sent.
    """
    for frame in page.frames:
        if belongs(frame.url) and await bounded(frame.evaluate(_STILL_ASKS)):
            return True
    return False


async def _code_field(host: _Host, belongs: Callable[[str], bool]) -> Locator | None:
    """The code field the site shows after the password, awaited a bounded time (A3).

    Typed only where the kept site's page DECLARES a one-time code and its form sends to the
    same site; anywhere else, or when none came in time, None: the outcome then says whether
    the site still asks.
    """
    deadline = time.monotonic() + _NEXT_STEP_SECONDS
    while time.monotonic() < deadline:
        page = host._open_page()
        if not belongs(page.url):
            return None
        for frame in page.frames:
            if not belongs(frame.url):
                continue
            found: dict[str, Any] | None = await bounded(frame.evaluate(_CODE_FIELD))
            if found:
                if site_of(str(found["action"] or "")) != site_of(page.url):
                    return None
                return frame.locator("input").nth(found["code"])
        await asyncio.sleep(_NEXT_STEP_POLL_SECONDS)
    return None


async def _type_ready(field: Locator | None, value: str) -> None:
    """Type ``value`` into ``field`` and keep the focus there, for the Enter that sends it.

    Raises:
        SignInRefused: ``NO_FORM`` when the step shows no such field.
    """
    if field is None:
        raise SignInRefused(SignInRefusal.NO_FORM)
    await field.fill(value, timeout=action_timeout_ms())
    await field.focus(timeout=action_timeout_ms())


async def _password_step(host: _Host, belongs: Callable[[str], bool]) -> _Fields:
    """The password field the site shows after the identifier, awaited a bounded time.

    Raises:
        SignInRefused: ``NO_PASSWORD_STEP`` when none came in time; ``ELSEWHERE`` when the
            page left the kept site or its form sends elsewhere.
    """
    deadline = time.monotonic() + _NEXT_STEP_SECONDS
    while time.monotonic() < deadline:
        page = host._open_page()
        if not belongs(page.url):
            raise SignInRefused(SignInRefusal.ELSEWHERE)
        fields = await _sign_in_fields(page, belongs)
        if fields is not None and fields.password is not None:
            return fields
        await asyncio.sleep(_NEXT_STEP_POLL_SECONDS)
    raise SignInRefused(SignInRefusal.NO_PASSWORD_STEP)


class SessionSignIn:
    """A session signs in with a kept login, as the act the person confirmed."""

    async def sign_in_refusal(self: _Host, belongs: Callable[[str], bool]) -> SignInRefusal | None:
        """Why a sign-in would be refused on this page now; None when its form is ready.

        The act's own reading, asked before any card: the person is asked to confirm a sign-in
        only on a page whose form LIA could fill (measured on dev, 2026-12-11: a booking grid
        offering only a link to sign in). It reads, and types nothing.

        Args:
            belongs: Whether an address is the kept site (``vault/sign_in.page_is_site``).

        Returns:
            ``ELSEWHERE`` when the page or its form is not the kept site, ``NO_FORM`` when the
            page shows no sign-in form, None when the act could type there.
        """
        try:
            await _form_ready(self._open_page(), belongs)
        except SignInRefused as refused:
            return refused.reason
        return None

    async def sign_in_with(
        self: _Host, credentials: Credentials, belongs: Callable[[str], bool]
    ) -> SignInOutcome:
        """Type the login into the kept site's sign-in form and send it, once.

        Args:
            credentials: What to type.
            belongs: Whether an address is the kept site (``vault/sign_in.page_is_site``).

        Returns:
            How it went once sent.

        Raises:
            SignInRefused: Nothing was sent: no sign-in form of the site, a page or a form
                elsewhere, no password step after the identifier.
        """
        fields = await _form_ready(self._open_page(), belongs)
        if fields.password is None:
            await _type_ready(fields.identifier, credentials.username)
            await self.press_key("Enter", confirmed=True)
            fields = await _password_step(self, belongs)
        elif fields.identifier is not None:
            await fields.identifier.fill(credentials.username, timeout=action_timeout_ms())
        await _type_ready(fields.password, credentials.password)
        try:
            await self.press_key("Enter", confirmed=True)
            if credentials.code is not None:
                code_field = await _code_field(self, belongs)
                if code_field is not None:
                    await _type_ready(code_field, await credentials.code())
                    await self.press_key("Enter", confirmed=True)
            asks = await _still_asks(self._open_page(), belongs)
        except Exception:
            # From the Enter on, the password may have left: never said « not sent ».
            return SignInOutcome.UNCERTAIN
        return SignInOutcome.UNCERTAIN if asks else SignInOutcome.SUBMITTED


__all__ = [
    "Credentials",
    "SessionSignIn",
    "SignInAsked",
    "SignInOutcome",
    "SignInRefusal",
    "SignInRefused",
]
