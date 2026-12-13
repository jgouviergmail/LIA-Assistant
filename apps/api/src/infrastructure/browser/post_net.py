"""Nothing is sent in the person's name without a decision (ADR-059 amendments (g) and (k)).

The browser agent acts alone until an act commits the person, and an act commits them only
through what it carries of them (``stakes.py``): a way to reach or name them, or their account
on the site. A click or an Enter that would send such a form is held BEFORE it happens
(``commitments.py``). This net is the second line, on the wire, for what that reading cannot
see — and it judges by the same rule:

- every document a page posts asks it, at any time: a script's ``form.submit()`` behind a
  link, a page posting a form on its own. One that carries nothing of the person leaves (a
  search by date, a day changed by a script); one that does is held;
- while an act of the agent's runs, what the document it began on sends by script (``fetch``,
  XHR, a beacon) asks it too. What the page sends on its own between two acts, what the next
  page sends while it loads, what a frame of another site sends, are not the act's: they pass.

A held request is remembered for the act that set it off, which becomes the person's card,
with why it waits and the typed contacts it carried. A document answers to the act when it
comes from the page itself or from the act's frame: what another frame posts is refused in
silence — nothing leaves, and the act is not charged with what it did not send. The guard
refuses a held request with ``ERR_ABORTED``, which commits no error page: the page stays
where it stood, its form filled, so the act can be replayed once confirmed.

The act the person confirmed runs as theirs: whatever it sends leaves. When its card was built
from a document the net held, a PERMIT names that document — its method, its address and the
exact body the card showed — and while the permit stands no other document leaves: a replay
that would post anything else is held again. A multipart body is compared without its
boundary, which the browser draws anew per request. A redirect hop never reaches the net:
Playwright routes the first address of a chain only (measured on 1.63, 2026-12-06), so a 307
that sends a permitted POST on, to a hop the guard judged before answering, belongs to the act
its permit named.

While the person drives the page (ADR-403), everything it sends is their own act.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urldefrag

from src.infrastructure.browser.stakes import ContextStakes, Stake, site_of

_BOUNDARY = re.compile(r"boundary=\"?([^\";]+)\"?", re.IGNORECASE)
#: The requests a page sends by script; the others (an image, a report) are not its sends.
_SENDS = frozenset({"fetch", "xhr", "ping"})


class SentRequest(Protocol):
    """What the net reads of a request; Playwright's ``Request`` has it all."""

    @property
    def method(self) -> str: ...

    @property
    def url(self) -> str: ...

    @property
    def resource_type(self) -> str: ...

    @property
    def headers(self) -> dict[str, str]: ...

    @property
    def post_data_buffer(self) -> bytes | None: ...


@dataclass(frozen=True, slots=True)
class PostIdentity:
    """A request the net compares or remembers.

    Attributes:
        method: The HTTP method, upper case.
        url: The address it is sent to, its fragment removed.
        body_digest: The digest of what it sends; None in a permit admits any body.
        document: Whether it is a document (a navigation) rather than a page's send.
    """

    method: str
    url: str
    body_digest: str | None = None
    document: bool = True

    def admits(self, posted: PostIdentity) -> bool:
        """Whether this permit names ``posted``, a request as the net compared it."""
        return (
            self.method == posted.method
            and self.url == posted.url
            and self.body_digest in (None, posted.body_digest)
        )


@dataclass(frozen=True, slots=True)
class HeldSend:
    """A request the net held for the act that sent it.

    Attributes:
        identity: What it would have sent.
        stakes: Why it waits for the person; empty for a document the confirmed act was
            not confirmed for (its permit names another).
        carried: The typed contacts it carried (the field's name, the value): what a card
            shows when the page has no form to read them from.
    """

    identity: PostIdentity
    stakes: tuple[Stake, ...] = ()
    carried: tuple[tuple[str, str], ...] = ()


def identity_of(request: SentRequest) -> PostIdentity:
    """The identity of a request, its body digested without a multipart boundary.

    Args:
        request: The request the guard intercepted.

    Returns:
        Its method, address, body digest and whether it is a document.
    """
    body = request.post_data_buffer or b""
    found = _BOUNDARY.search(request.headers.get("content-type", ""))
    if found:
        body = body.replace(found.group(1).encode("latin-1"), b"--boundary--")
    return PostIdentity(
        method=request.method.upper(),
        url=urldefrag(request.url)[0],
        body_digest=hashlib.sha256(body).hexdigest(),
        document=request.resource_type == "document",
    )


class PostNet:
    """What ONE browser context carries of the person, and what its acts may send.

    Its acts run one at a time (the session's action lock): one permit, one running act and
    one held request at a time are all an act needs.
    """

    def __init__(self) -> None:
        #: What the context carries of the person: the rule every request is judged by.
        self.stakes = ContextStakes()
        self._permit: PostIdentity | None = None
        self._held: HeldSend | None = None
        self._passed: PostIdentity | None = None
        #: An act of the agent's runs: what its document sends by script is its own.
        self._acting = False
        #: The running act is the one the person confirmed: what it sends is theirs.
        self._confirmed = False
        #: The person drives the page (ADR-403): what is sent is their own act, and passes.
        self._person_drives = False

    def give_wheel(self) -> None:
        """The person takes the wheel: everything the page sends is theirs, and passes."""
        self._person_drives = True

    def take_wheel(self) -> None:
        """The person let go: the net judges the agent's acts again."""
        self._person_drives = False

    @property
    def person_drives(self) -> bool:
        """Whether the person holds the wheel: what the page sends or opens is their own act."""
        return self._person_drives

    def permit(self, identity: PostIdentity) -> None:
        """Name the ONE document the act about to run may post: a held document, confirmed."""
        self._permit = identity
        self._passed = None

    def begin_act(self, *, confirmed: bool = False) -> None:
        """An act of the agent's is about to run: what its document sends answers to it.

        Args:
            confirmed: Whether it is the act the person confirmed, which sends as theirs.
        """
        self._acting = True
        self._confirmed = confirmed

    def revoke(self) -> None:
        """The act is over: its permit names nothing, its sends are the page's own again."""
        self._permit = None
        self._acting = False
        self._confirmed = False

    def holds(self, request: SentRequest, *, of_act: bool, page_url: str) -> bool:
        """Whether a request waits for the person; the act's first held one names the act.

        Args:
            request: A request that is no read by HTTP's contract.
            of_act: Whether it answers to the running act — a document from the page itself
                or the act's frame; a script's send from the document the act began on.
            page_url: The address of the page it leaves.

        Returns:
            True when it is held: nothing leaves.
        """
        if self._person_drives:
            return False
        document = request.resource_type == "document"
        if document and self._permit is not None:
            held = self._beside_its_permit(request, self._permit)
        elif self._confirmed or not (document or self._answers(request, of_act)):
            return False
        else:
            held = self._judged(request, page_url)
        if held is None:
            return False
        if of_act and self._held is None:
            self._held = held
        return True

    def _answers(self, request: SentRequest, of_act: bool) -> bool:
        """Whether a script's send answers to the running act: its document's, while it runs."""
        return self._acting and of_act and request.resource_type in _SENDS

    def _beside_its_permit(self, request: SentRequest, permit: PostIdentity) -> HeldSend | None:
        """A document posted while a permit stands: the one it names leaves, no other does."""
        identity = identity_of(request)
        if permit.admits(identity):
            self._permit, self._passed = None, identity
            return None
        return HeldSend(identity)

    def _judged(self, request: SentRequest, page_url: str) -> HeldSend | None:
        """A request held for what it carries of the person; None when it carries nothing."""
        stakes, carried = self.stakes.of_send(
            method=request.method,
            url=request.url,
            resource_type=request.resource_type,
            content_type=request.headers.get("content-type", ""),
            body=request.post_data_buffer or b"",
            page_url=page_url,
        )
        return HeldSend(identity_of(request), stakes, carried) if stakes else None

    def take_held(self) -> HeldSend | None:
        """The request held since the last call, if any (then forgotten)."""
        held, self._held = self._held, None
        return held

    def take_passed(self) -> PostIdentity | None:
        """The permitted document that left since the last permit, if any (then forgotten)."""
        passed, self._passed = self._passed, None
        return passed


__all__ = ["HeldSend", "PostIdentity", "PostNet", "SentRequest", "identity_of", "site_of"]
