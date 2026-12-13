"""What a form element is, read from the page, before the browser touches it.

A field is a secret the browser never types (a password, a card, a one-time code: the
person's alone), a list of options chosen by label, a box to check, or text. It comes with
what it states of itself: its name on the page, its type, what its ``autocomplete`` declares
it takes. An element is covered when another one lies over its centre, where a click lands:
said at once, where Playwright would retry until the action timeout and fail without saying
why.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from src.infrastructure.browser.bounds import action_timeout_ms, bounded
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason

if TYPE_CHECKING:
    from playwright.async_api import Locator

#: How a field and a control are named, which fields are filled, and which are secret: ONE
#: reading for the field a value is typed in and for the form an act would send. A secret is
#: said by the field's type or by any name its ``autocomplete`` lists, wherever it stands
#: (``section-pay cc-number``). A box or a radio counts when it is chosen, named by its group
#: (a fieldset's legend) and worth its own label: a card reads « Size: Medium », never every
#: option with its code (measured on a live order form). A list is worth the words of its
#: chosen option; a label's name leaves out the controls it wraps. A form's own properties are
#: read where the browser keeps them: a control named « action », « elements » or
#: « noValidate » stands in their place on the form itself (measured on a live booking site,
#: 2026-12-11: a hidden « action » field read the form as sent nowhere).
FIELD_HELPERS = """
  const formProperty = (form, name) =>
    Object.getOwnPropertyDescriptor(HTMLFormElement.prototype, name).get.call(form);
  const sendsTo = (form) => formProperty(form, 'action');
  const controlsOf = (form) => [...formProperty(form, 'elements')];
  const passesChecks = (form) => formProperty(form, 'noValidate')
    || HTMLFormElement.prototype.checkValidity.call(form);
  const declared = (e) => (e.getAttribute('autocomplete') || '').toLowerCase().split(/\\s+/);
  const secret = (e) => e.type === 'password' || declared(e).some((name) =>
    name.startsWith('cc-') || ['current-password', 'new-password', 'one-time-code'].includes(name));
  const choice = (e) => e.type === 'checkbox' || e.type === 'radio';
  const words = (node) => {
    const copy = node.cloneNode(true);
    copy.querySelectorAll('input, select, textarea, button').forEach((c) => c.remove());
    return (copy.textContent || '').replace(/\\s+/g, ' ').trim();
  };
  const labelled = (e) => (e.labels && e.labels[0] ? words(e.labels[0]) : '')
    || (e.getAttribute('aria-label') || '').trim();
  const group = (e) => {
    const set = e.closest('fieldset, [role=radiogroup], [role=group]');
    const legend = set && set.querySelector('legend');
    return (legend ? words(legend) : '') || (set ? (set.getAttribute('aria-label') || '').trim() : '');
  };
  const named = (e) => (choice(e) ? group(e) || e.name || labelled(e)
    : labelled(e) || e.name || e.id || '').trim();
  const valueOf = (e) => (choice(e) ? labelled(e) || e.value
    : e.tagName === 'SELECT' ? [...e.selectedOptions].map((o) => o.text.trim()).join(', ')
    : String(e.value));
  const control = (e) => (e.innerText || e.value || e.getAttribute('aria-label')
    || e.getAttribute('alt') || e.getAttribute('title') || '').trim();
  const filled = (form) => controlsOf(form).filter((e) => ['INPUT', 'TEXTAREA', 'SELECT']
    .includes(e.tagName) && !['hidden', 'submit', 'button', 'image', 'reset', 'file']
    .includes(e.type) && (choice(e) ? e.checked : e.value));
  const shown = (fields) => fields.filter((e) => !secret(e)).map((e) => [named(e), valueOf(e)]);
"""

#: What a form element is, and what it states of itself.
_FIELD = "(element) => {" + FIELD_HELPERS + """
  const role = element.getAttribute('role');
  const kind = secret(element) ? 'secret'
    : element.tagName === 'SELECT' ? 'list'
    : (choice(element) || ['checkbox', 'radio', 'switch'].includes(role)) ? 'check' : 'text';
  return {
    kind,
    options: kind === 'list' ? [...element.options].map((option) => option.label.trim()) : [],
    name: named(element),
    type: element.type || '',
    autocomplete: element.getAttribute('autocomplete') || '',
  };
}"""

#: The text naming what covers an element at its centre, or null when nothing does.
_COVERING = """(element) => {
  element.scrollIntoView({block: 'center', inline: 'center'});
  const box = element.getBoundingClientRect();
  if (!box.width || !box.height) return null;
  const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
  if (!hit || hit === element || element.contains(hit) || hit.contains(element)) return null;
  // A box drawn over a styled control, inside its own label, passes the click on to it.
  if ([...(element.labels || [])].some((label) => label.contains(hit))) return 'label';
  return 'covered';
}"""

#: Labels that read as « checked » when a form field sets a box.
CHECKED_WORDS = frozenset({"true", "yes", "on", "checked", "1", "oui", "x"})


class Cover(StrEnum):
    """What lies over an element's centre, where a click lands."""

    #: Another element: a banner, a dialog, an overlay. The click would reach it instead.
    OTHER = "covered"
    #: Something inside the element's own label (a styled checkbox's drawn box): the click
    #: reaches the element through its label, as a person's does.
    OWN_LABEL = "label"


@dataclass(frozen=True, slots=True)
class FieldRead:
    """A form element as the page states it.

    Attributes:
        kind: ``secret`` (never typed), ``list``, ``check`` or ``text``.
        options: A list's labels, in its order.
        name: How the field is named on the page (its label, else its own name).
        input_type: Its ``type`` (``text``, ``email``, ``textarea``…).
        autocomplete: Its ``autocomplete`` attribute, as written.
    """

    kind: str
    options: tuple[str, ...]
    name: str
    input_type: str
    autocomplete: str


async def cover_of(locator: Locator) -> Cover | None:
    """What lies over an element's centre once scrolled into view; None when nothing does."""
    found = await bounded(locator.evaluate(_COVERING))
    return None if found is None else Cover(found)


async def read_field(locator: Locator) -> FieldRead:
    """What a form element is and states of itself, read before it is touched."""
    read = await bounded(locator.evaluate(_FIELD))
    return FieldRead(
        kind=str(read["kind"]),
        options=tuple(str(label) for label in read["options"]),
        name=str(read["name"]),
        input_type=str(read["type"]),
        autocomplete=str(read["autocomplete"]),
    )


async def options_named(locator: Locator, labels: list[str]) -> list[str]:
    """The exact labels of a list's options that ``labels`` name, case and blanks aside.

    Raises:
        BrowserRefusal: ``NOT_A_LIST`` for an element with no options; ``NO_SUCH_OPTION``
            when a label names none (said at once, never after the action timeout).
    """
    field = await read_field(locator)
    if field.kind != "list":
        raise BrowserRefusal(BrowserRefusalReason.NOT_A_LIST)
    by_label = {" ".join(option.split()).casefold(): option for option in field.options}
    chosen = []
    for label in labels:
        option = by_label.get(" ".join(label.split()).casefold())
        if option is None:
            raise BrowserRefusal(BrowserRefusalReason.NO_SUCH_OPTION)
        chosen.append(option)
    return chosen


@dataclass(frozen=True, slots=True)
class PlannedField:
    """One field of a form to fill, checked with every other before the first is touched.

    Attributes:
        locator: The field.
        kind: ``list``, ``check`` or any field that takes typed text.
        value: The text to type, the labels of the options to choose, or a box's word.
        through_label: A box its label covers is checked through the label.
    """

    locator: Locator
    kind: str
    value: str | list[str]
    through_label: bool = False


async def fill_planned(plan: Sequence[PlannedField]) -> None:
    """Fill the planned fields in order: a list chosen, a box checked, any other typed.

    Args:
        plan: The fields, every one already checked (``BrowserSession.fill_form``).
    """
    for field in plan:
        if field.kind == "list":
            await field.locator.select_option(label=field.value, timeout=action_timeout_ms())
        elif field.kind == "check":
            checked = str(field.value).strip().lower() in CHECKED_WORDS
            await field.locator.set_checked(
                checked, timeout=action_timeout_ms(), force=field.through_label
            )
        else:
            await field.locator.fill(str(field.value), timeout=action_timeout_ms())


__all__ = [
    "CHECKED_WORDS",
    "FIELD_HELPERS",
    "Cover",
    "FieldRead",
    "PlannedField",
    "cover_of",
    "fill_planned",
    "options_named",
    "read_field",
]
