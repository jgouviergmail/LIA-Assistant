"""Every acting application operation has its card, or a stated reason to have none (ADR-410).

The card of an application operation used to be one generic dump for 146
operations; a card is now declared per operation, and there is no other. An
operation nobody declared would ask with no card at all, so the boot refuses
it (ADR-085 pattern): each acting operation is titled in the six languages,
and is exactly one of

- **declared** — a view in :data:`~.registry.OPERATION_VIEWS`;
- **silent** — it can never ask (every setting it names is confirmation-free),
  which is derived from ``confirmation_policy``, never declared here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final

from src.core.i18n_application_cards import (
    APPLICATION_CARD_TITLES,
    CARD_LANGUAGE_KEY,
    card_cancel_key,
)
from src.core.i18n_drafts import DRAFT_CANCEL_MESSAGES, DRAFT_PREVIEW_LABELS
from src.domains.agents.application.cards.engine import (
    KIND_ICONS,
    OTHER_CHANGE,
    SETTING_LABEL_PREFIX,
    WORD_NOTHING,
)
from src.domains.agents.application.cards.model import Kind, Nature, View
from src.domains.agents.application.cards.registry import FAMILIES, OPERATION_VIEWS
from src.domains.agents.application.confirmation_policy import never_requires_confirmation
from src.domains.agents.application.operation_spec import (
    ApplicationOperationSpec,
    OperationKind,
)
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.display.icons import Icons

__all__ = [
    "assert_operation_card_completeness",
    "card_defects",
    "drawable_icons",
]

#: The words the door itself reads, beside the ones the views name.
_DOOR_WORDS: Final = (
    WORD_NOTHING,
    OTHER_CHANGE,
    CARD_LANGUAGE_KEY,
    "card.validity",
    "application_unavailable",
)
_CHOICE_KINDS: Final = frozenset({Kind.CHOICE, Kind.TALLY})


def _named(names: Iterable[str]) -> str:
    return ", ".join(sorted(names))


def _title_defects(acting: Mapping[str, ApplicationOperationSpec]) -> list[str]:
    defects: list[str] = []
    for language, titles in APPLICATION_CARD_TITLES.items():
        if untitled := acting.keys() - titles.keys():
            defects.append(f"no title ({language}): {_named(untitled)}")
        if unknown := titles.keys() - acting.keys():
            defects.append(f"a title for no acting operation ({language}): {_named(unknown)}")
        if empty := {key for key, title in titles.items() if not title.strip()}:
            defects.append(f"an empty title ({language}): {_named(empty)}")
    return defects


def _partition_defects(acting: Mapping[str, ApplicationOperationSpec]) -> list[str]:
    declared = set(OPERATION_VIEWS)
    silent = {
        operation
        for operation, spec in acting.items()
        if never_requires_confirmation(operation, spec.input_model.model_fields)
    }
    defects: list[str] = []
    if uncarded := acting.keys() - declared - silent:
        defects.append(f"no declared card: {_named(uncarded)}")
    if unknown := declared - acting.keys():
        defects.append(f"a card for no acting operation: {_named(unknown)}")
    if asked_never := declared & silent:
        defects.append(f"a card for an operation that never asks: {_named(asked_never)}")
    return defects


def _labels_of(view: View, spec: ApplicationOperationSpec) -> set[str]:
    """Every vocabulary key the card of one operation can read."""
    read = (*view.facts, *view.returned)
    labels = {fact.label for fact in read} | {item.label for item in view.consequences}
    if view.flat:
        labels |= {f"{SETTING_LABEL_PREFIX}{name}" for name in spec.input_model.model_fields}
    return labels


def _view_defects(operation: str, view: View, spec: ApplicationOperationSpec) -> list[str]:
    defects: list[str] = []
    if view.family not in FAMILIES:
        defects.append(f"{operation}: unknown family {view.family!r}")
    if not view.flat and not view.facts and not view.consequences:
        # An act with nothing to show still says what follows it (an export's
        # preparation): a card with neither says nothing at all.
        defects.append(f"{operation}: a card that says nothing (no fact, no consequence)")
    if unnamed := [
        fact.path
        for fact in (*view.facts, *view.returned)
        if fact.kind in _CHOICE_KINDS and not fact.choices
    ]:
        defects.append(f"{operation}: a choice with no vocabulary: {_named(unnamed)}")
    wanted = _labels_of(view, spec)
    for language, labels in DRAFT_PREVIEW_LABELS.items():
        if missing := wanted - labels.keys():
            defects.append(f"{operation}: no word ({language}) for {_named(missing)}")
    return defects


def _door_defects() -> list[str]:
    defects: list[str] = []
    for language, labels in DRAFT_PREVIEW_LABELS.items():
        if missing := set(_DOOR_WORDS) - labels.keys():
            defects.append(f"no word ({language}) for {_named(missing)}")
    wanted = {card_cancel_key(nature.value) for nature in Nature}
    for language, messages in DRAFT_CANCEL_MESSAGES.items():
        if missing := wanted - messages.keys():
            defects.append(f"no refusal wording ({language}) for {_named(missing)}")
    return defects


def card_defects() -> list[str]:
    """Everything that leaves an acting operation without a complete card.

    Returns:
        One sentence per defect, empty when every operation is covered.
    """
    acting = {
        spec.operation_id: spec
        for spec in APPLICATION_OPERATIONS.all()
        if spec.kind is not OperationKind.READ
    }
    defects = [*_title_defects(acting), *_partition_defects(acting), *_door_defects()]
    for operation, view in OPERATION_VIEWS.items():
        if (spec := acting.get(operation)) is not None:
            defects.extend(_view_defects(operation, view, spec))
    return defects


def drawable_icons() -> set[str]:
    """Every icon the card of a declared operation can draw.

    The chat redraws a known Material Symbols name in the person's icon style;
    a unit test holds this set inside the names it knows.

    Returns:
        The icon names: what heads a card, what its rows, consequences and foot wear.
    """
    icons = {Icons.DELETE, Icons.EDIT, Icons.TIMER, Icons.INFO, *KIND_ICONS.values()}
    icons |= {family.icon for family in FAMILIES.values()}
    for view in OPERATION_VIEWS.values():
        icons |= {fact.icon for fact in view.facts if fact.icon}
        icons |= {item.icon for item in view.consequences}
    return icons


def assert_operation_card_completeness() -> None:
    """Refuse an acting application operation with no complete card.

    Called from the lifespan startup and by a unit test.

    Raises:
        AssertionError: Naming every defect, so one boot says them all.
    """
    defects = card_defects()
    if defects:
        raise AssertionError(
            f"{len(defects)} application card defect(s): "
            + "; ".join(defects)
            + ". See src/domains/agents/application/cards/."
        )
