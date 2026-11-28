"""The rich-HTML vocabulary of a model-authored answer, declared once (ADR-177).

In the ``html`` and ``html_cards`` display modes the response model writes its
answer as a ``lia-response`` document, in a closed vocabulary of components the
host stylesheet draws (``apps/web/src/styles/lia-components.css``). The model is
the only author of that markup, so nothing it writes can be taken on trust: on
2026-11-23 a key-value list written on a ``div`` and ended as a ``dl`` laid a
whole daily briefing out as the cells of one grid.

This module is the one declaration of that vocabulary. Three readers hold to it:

- :mod:`~src.domains.agents.display.response_structure` repairs an answer that
  departs from it, in the token stream and in the archived text alike;
- ``html_response_directive.txt`` teaches it: every component here is shown
  there, and every snippet shown there passes the normaliser unchanged
  (``test_html_response_vocabulary_guard.py``, ADR-284);
- the stylesheet draws it (``test_html_directive_css_sync.py``).

A component declares the element it is written on and the BLOCK elements it may
directly hold. Inline content is never refused: only a block a component's
layout cannot hold ends it, which is what bounds the damage of an end tag the
model forgot.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

#: The class of the single root every HTML answer is wrapped in.
RESPONSE_ROOT_CLASS: Final = "lia-response"


@dataclass(frozen=True, slots=True)
class ResponseComponent:
    """One rich component of the vocabulary.

    Attributes:
        css_class: The class that names the component.
        element: The element the component is written on.
        holds: The block-level elements it may directly hold; ``None`` when it
            holds any flow content (a callout, a disclosure).
        parts: The classes of its own parts (BEM elements).
        modifiers: The classes that vary it (a tone, a kind).
    """

    css_class: str
    element: str
    holds: frozenset[str] | None
    parts: tuple[str, ...] = ()
    modifiers: tuple[str, ...] = ()


#: Every component the directive teaches, in the order it lists them.
RESPONSE_COMPONENTS: Final[tuple[ResponseComponent, ...]] = (
    ResponseComponent(
        css_class="lia-callout",
        element="div",
        holds=None,
        parts=("lia-callout__title",),
        modifiers=(
            "lia-callout-info",
            "lia-callout-success",
            "lia-callout-warning",
            "lia-callout-error",
        ),
    ),
    ResponseComponent(
        css_class="lia-chip",
        element="span",
        holds=frozenset(),
        modifiers=("lia-chip--green", "lia-chip--amber", "lia-chip--red", "lia-chip--indigo"),
    ),
    ResponseComponent(css_class="lia-collapsible", element="details", holds=None),
    ResponseComponent(css_class="lia-kv", element="dl", holds=frozenset({"dt", "dd"})),
    ResponseComponent(css_class="lia-columns", element="div", holds=frozenset({"div"})),
    ResponseComponent(css_class="lia-steps", element="ol", holds=frozenset({"li"})),
    ResponseComponent(css_class="lia-stats", element="div", holds=frozenset({"div"})),
    ResponseComponent(
        css_class="lia-stat",
        element="div",
        holds=frozenset({"div"}),
        parts=("lia-stat__value", "lia-stat__label"),
        modifiers=("lia-stat--good", "lia-stat--warn", "lia-stat--bad", "lia-stat--info"),
    ),
    ResponseComponent(
        css_class="lia-lead",
        element="div",
        holds=None,
        parts=("lia-lead__kicker", "lia-lead__title"),
    ),
    ResponseComponent(css_class="lia-timeline", element="ol", holds=frozenset({"li"})),
    ResponseComponent(
        css_class="lia-rows",
        element="ul",
        holds=frozenset({"li"}),
        parts=("lia-rows__meta",),
    ),
)

#: The components by the class that names them.
COMPONENT_BY_CLASS: Final[Mapping[str, ResponseComponent]] = MappingProxyType(
    {component.css_class: component for component in RESPONSE_COMPONENTS}
)

#: The headings that open a section of the answer. No component holds a section:
#: every component still open when one starts ends there.
SECTION_HEADINGS: Final[frozenset[str]] = frozenset({"h2"})

#: Classes the directive may write that name no component of this vocabulary:
#: the root, and the icon font the host draws inside a chip.
HOST_CLASSES: Final[frozenset[str]] = frozenset({RESPONSE_ROOT_CLASS, "material-symbols-outlined"})


def declared_classes() -> frozenset[str]:
    """Every class the vocabulary declares: components, their parts and modifiers.

    Returns:
        The classes a model-authored answer may carry.
    """
    classes = set(HOST_CLASSES)
    for component in RESPONSE_COMPONENTS:
        classes.update((component.css_class, *component.parts, *component.modifiers))
    return frozenset(classes)
