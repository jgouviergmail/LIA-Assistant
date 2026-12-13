"""What an action would send, read on the page BEFORE it happens (ADR-059, decision Q1).

An act commits the person through what it carries of them and nothing else (``stakes.py``,
amendment (k)). A click on a form's submit control, or Enter in one of its fields, sends a
form: this module reads it on the page — its method, its address, whether the browser would
send it at all, every filled field with what the field declares it takes — and the context's
stakes say whether sending it carries something of the person. It then waits for them.

Three kinds of commitment, each replayed its own way once the person confirms it:

- ``form``: read before the act, as above. Its replay checks the page's fingerprint (page,
  form, values, control), then runs as the person's confirmed act.
- ``document``: a document a page posted that no reading announced (a script's
  ``form.submit()`` behind a link), held by the post net (``post_net.py``) and turned into the
  same card; its replay must post the exact body the card was built from.
- ``send``: what a script sent while an act ran (a control outside any form, a form its own
  script sends), held by the net the same way. Its replay checks the page, the control and
  the values, then runs as the person's confirmed act.

No word of any language is read, and no shape of a form: a posted search for a date commits
nothing, an e-mail address typed in a plain field does (measured on 173 forms of real pages,
2026-12-09). A form the browser would not send — a required field left empty — commits
nothing; neither does one that only closes a dialog.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urldefrag, urlparse

from src.infrastructure.browser.form_fields import FIELD_HELPERS

if TYPE_CHECKING:
    from playwright.async_api import ElementHandle, Frame, Locator

    from src.infrastructure.browser.post_net import HeldSend
    from src.infrastructure.browser.stakes import Stake

CommitmentKind = Literal["form", "document", "send"]

#: Fields a card shows (the rest are counted by the form's fingerprint), and their bounds.
_FIELDS_SHOWN = 12
_NAME_CHARS = 40
_VALUE_CHARS = 80

#: The facts of the form an action would send; null when it sends none. Each filled field
#: comes with what it declares it takes (its type, its ``autocomplete``): the page's own words.
_FACTS = "(el, enter) => {" + FIELD_HELPERS + """
  const tag = el.tagName;
  const isSubmit = (tag === 'BUTTON' && el.type === 'submit')
    || (tag === 'INPUT' && ['submit', 'image'].includes(el.type));
  const notText = ['submit', 'image', 'button', 'reset', 'checkbox', 'radio', 'file', 'hidden'];
  const inField = tag === 'INPUT' && !notText.includes(el.type);
  const form = el.form || el.closest('form');
  // A click sends a form from its submit control; Enter sends it from that control too, and
  // from any of its text fields.
  if (!form || !(isSubmit || (enter && inField))) return null;
  // A submit control may send elsewhere, or otherwise, than its form says.
  const own = isSubmit ? el : null;
  const method = ((own && own.getAttribute('formmethod')) || form.getAttribute('method')
    || 'get').toLowerCase();
  if (method === 'dialog') return null;  // it closes a dialog and sends nothing
  const fields = filled(form);
  return {
    method,
    action: own && own.getAttribute('formaction')
      ? new URL(own.getAttribute('formaction'), document.baseURI).href : sendsTo(form),
    // The browser refuses to send a form its own checks find invalid (a required field
    // left empty): that act sends nothing, so it commits nothing.
    valid: (own !== null && own.formNoValidate) || passesChecks(form),
    secret: fields.some(secret),
    label: isSubmit ? control(el) : named(el),
    fields: fields.filter((e) => !secret(e)).map((e) => [named(e), valueOf(e),
      e.type || '', e.getAttribute('autocomplete') || '']),
  };
}"""

#: What an act the net held shows: the control acted on, and the form it sent.
_HELD_FACTS = "(el, action) => {" + FIELD_HELPERS + """
  const posted = [...document.querySelectorAll('form')].find((f) => sendsTo(f).split('#')[0] === action
    && (f.getAttribute('method') || 'get').toLowerCase() === 'post');
  const field = el && ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName);
  const own = el ? (el.form || el.closest('form')) : null;
  const form = posted || own;
  return {
    label: el ? (field ? named(el) : control(el)) : '',
    fields: form ? shown(filled(form)) : [],
  };
}"""


@dataclass(frozen=True, slots=True)
class Commitment:
    """An act the person confirms: what it sends, where, why, and how they will recognise it.

    Attributes:
        url: The page the act starts on, its fragment removed.
        label: The control's name (or the field's, for Enter).
        method: ``get`` or ``post`` (for a send, the request's method).
        action: The address the form is sent to (for a send, the request's), no fragment.
        fields: The filled fields a card shows (name, value), secret fields never.
        enter: Whether the act is Enter in a field rather than a click.
        fingerprint: What the replay checks before acting: the page, the form, its values,
            the control — and, for a ``document``, the exact body it posts.
        kind: How the act was held, hence how it is replayed (``form``, ``document``,
            ``send``: the module's docstring).
        body_digest: For a ``document``, the digest of the exact body: its replay passes
            only with that body. None for the two other kinds.
        reasons: Why it waits for the person (``stakes.Stake``): what it carries of them.
    """

    url: str
    label: str
    method: str
    action: str
    fields: tuple[tuple[str, str], ...]
    enter: bool
    fingerprint: str
    kind: CommitmentKind = "form"
    body_digest: str | None = None
    reasons: tuple[Stake, ...] = ()


class CommitmentHeld(Exception):
    """An act that commits was stopped before anything left: it waits for the person.

    Raised by the session when the post net held what an act sent; the page tools answer
    it as they answer a commitment read before the act.
    """

    def __init__(self, ref: str | None, commitment: Commitment) -> None:
        self.ref = ref
        self.commitment = commitment
        super().__init__("commitment held for the person's confirmation")


def _pairs(facts: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The fields of what was read as (name, value), whatever else each one states."""
    return [(str(field[0]), str(field[1])) for field in facts.get("fields") or []]


def _shown(pairs: Sequence[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
    """The fields a card shows: the first ones, each name and value bounded."""
    return tuple(
        (name[:_NAME_CHARS], value[:_VALUE_CHARS]) for name, value in pairs[:_FIELDS_SHOWN]
    )


def fingerprint_of(url: str, facts: Mapping[str, Any]) -> str:
    """The digest of what the person confirms: page, form, every non-secret value, control.

    Args:
        url: The page's address.
        facts: What was read; for a ``document``, ``body`` digests what it posts.

    Returns:
        A hex digest; any change to one of them gives another.
    """
    material = json.dumps(
        [
            urldefrag(url)[0],
            facts.get("method"),
            urldefrag(str(facts.get("action") or ""))[0],
            sorted(_pairs(facts)),
            facts.get("label"),
            facts.get("body"),
        ],
        ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def commitment_of(
    url: str,
    facts: Mapping[str, Any],
    *,
    enter: bool,
    reasons: tuple[Stake, ...],
    kind: CommitmentKind = "form",
) -> Commitment:
    """The commitment ``facts`` describe, its shown values bounded, its fingerprint whole.

    Args:
        url: The page's address.
        facts: What was read of the act (:func:`read_form`), or of a request the net held.
        enter: Whether the act is Enter in a field.
        reasons: Why it waits for the person.
        kind: How it was held.

    Returns:
        The commitment a card is built from.
    """
    action = urldefrag(str(facts.get("action") or ""))[0]
    # A control with no words of its own is named by where it sends.
    label = str(facts.get("label") or "") or urlparse(action).path or action
    body = facts.get("body")
    return Commitment(
        url=urldefrag(url)[0],
        label=label[: _NAME_CHARS * 2],
        method=str(facts.get("method")),
        action=action,
        fields=_shown(_pairs(facts)),
        enter=enter,
        fingerprint=fingerprint_of(url, facts),
        kind=kind,
        body_digest=str(body) if body is not None else None,
        reasons=reasons,
    )


async def read_form(target: Locator | ElementHandle, *, enter: bool) -> dict[str, Any] | None:
    """The form an action on ``target`` would send, read before it.

    Args:
        target: The control to click, or the field Enter would be pressed in.
        enter: Whether the action is Enter in the field.

    Returns:
        Its facts — ``method``, ``action``, ``valid``, ``secret``, ``label`` and its filled
        ``fields`` as ``(name, value, type, autocomplete)``; None when the action sends no
        form (a control outside any form, a key in a message, a dialog's button).
    """
    facts: dict[str, Any] | None = await target.evaluate(_FACTS, enter)
    return facts


async def frame_of(target: Locator | ElementHandle) -> Frame | None:
    """The frame an act's element lives in: the page's own, or the frame that holds it.

    Args:
        target: The control the act works on, or the focused field.

    Returns:
        Its frame; None when Playwright no longer knows it.
    """
    from playwright.async_api import ElementHandle as Handle

    if isinstance(target, Handle):
        return await target.owner_frame()
    handle = await target.element_handle()
    try:
        return await handle.owner_frame()
    finally:
        await handle.dispose()


async def held_commitment(
    target: Locator | ElementHandle | None, url: str, held: HeldSend, *, enter: bool
) -> Commitment:
    """The commitment a request the net held would have made (the second detector).

    A ``document`` keeps its exact body in its fingerprint: its replay posts that or nothing.
    A ``send`` keeps the page, the control and its form's values: its replay checks them
    again. With no form on the page, the card shows the typed contacts the request carried;
    they stay out of the fingerprint, which holds only what the page can be read for again.

    Args:
        target: The control the act clicked, or the field it pressed Enter in; None when
            no element had the focus.
        url: The page's address.
        held: What the held request would have sent, and why it waits.
        enter: Whether the act was Enter.

    Returns:
        The commitment.
    """
    read: dict[str, Any] = (
        await target.evaluate(_HELD_FACTS, held.identity.url)
        if target is not None
        else {"label": "", "fields": []}
    )
    document = held.identity.document
    facts = {
        **read,
        "method": held.identity.method.lower(),
        "action": held.identity.url,
        "body": held.identity.body_digest if document else None,
    }
    kind: CommitmentKind = "document" if document else "send"
    commitment = commitment_of(url, facts, enter=enter, reasons=held.stakes, kind=kind)
    if commitment.fields or not held.carried:
        return commitment
    return replace(commitment, fields=_shown(held.carried))


__all__ = [
    "Commitment",
    "CommitmentHeld",
    "CommitmentKind",
    "commitment_of",
    "fingerprint_of",
    "frame_of",
    "held_commitment",
    "read_form",
]
