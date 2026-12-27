"""The boot refuses a draft or an operation that could let a model pass for a person.

``drafts/disclosure.py`` declares how each draft of a lived-in account says a model wrote it;
this reads the declaration against what the application really has — every draft type, every
operation whose input names somebody — and is imported by the boot alone
(``infrastructure/startup/registry_drafts.py``): the declaration is read at every draft, and
the application's whole registry of operations has no place there.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Final, TypeAliasType, get_args

from pydantic import BaseModel, EmailStr

from src.domains.agents.application.operation_spec import OperationKind, OperationRegistry
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.drafts.disclosure import (
    DRAFT_DISCLOSURES,
    OPERATION_DISCLOSURES,
    WORDS_FIELDS,
    Disclosure,
)
from src.domains.agents.drafts.models import DraftType
from src.infrastructure.startup.errors import StartupCompletenessError

#: What names somebody in an operation's input when its type does not say it: another
#: account is an id like any other, and a sealed address is a string like any other.
_NAMES_SOMEBODY: Final = frozenset(
    {"peer_id", "assignee_user_id", "assignee_kind", "recipient", "recipients"}
)
#: The one draft that carries the sentence and holds no field for it: it is relayed, and its
#: relay signs the words it delivers.
_SIGNED_AT_DELIVERY: Final = frozenset({DraftType.PEER_MESSAGE})


def _types_in(annotation: Any) -> Iterator[Any]:
    """Every type an annotation holds, however deep: a union, a list, an alias."""
    if isinstance(annotation, TypeAliasType):
        yield from _types_in(annotation.__value__)
        return
    yield annotation
    for argument in get_args(annotation):
        yield from _types_in(argument)


def _names_somebody(model: type[BaseModel], seen: set[type[BaseModel]]) -> bool:
    """Whether a model holds an address or another account, itself or in what it holds."""
    seen.add(model)
    for name, field in model.model_fields.items():
        if name in _NAMES_SOMEBODY:
            return True
        for held in _types_in(field.annotation):
            if held is EmailStr:
                return True
            if (
                isinstance(held, type)
                and issubclass(held, BaseModel)
                and held not in seen
                and _names_somebody(held, seen)
            ):
                return True
    return False


def undeclared_outward_operations(
    registry: OperationRegistry = APPLICATION_OPERATIONS,
) -> list[str]:
    """The acting operations whose input names somebody and that declare nothing.

    Args:
        registry: The operations read — the application's own.

    Returns:
        Their identifiers, sorted; empty when the declaration is whole.
    """
    return sorted(
        spec.operation_id
        for spec in registry.all()
        if spec.kind is not OperationKind.READ
        and spec.operation_id not in OPERATION_DISCLOSURES
        and _names_somebody(spec.input_model, set())
    )


def assert_disclosure_complete() -> None:
    """Refuse the boot when a draft or an operation could let a model pass for a person.

    Raises:
        StartupCompletenessError: Naming every draft type nobody declared, every one that
            carries the sentence and holds no words to carry it, every operation that names
            somebody and declares nothing, and every declaration of no operation.
    """
    problems = [
        f"undeclared draft type {kind.value}" for kind in DraftType if kind not in DRAFT_DISCLOSURES
    ]
    signed = {
        kind for kind, (how, _reason) in DRAFT_DISCLOSURES.items() if how is Disclosure.SENTENCE
    }
    problems += [
        f"draft type {kind.value} carries the sentence and holds no words"
        for kind in sorted(signed - _SIGNED_AT_DELIVERY - set(WORDS_FIELDS))
    ]
    problems += [
        f"operation {operation} names somebody and declares nothing"
        for operation in undeclared_outward_operations()
    ]
    known = {spec.operation_id for spec in APPLICATION_OPERATIONS.all()}
    problems += [
        f"a declaration for no operation: {operation}"
        for operation in sorted(set(OPERATION_DISCLOSURES) - known)
    ]
    if problems:
        raise StartupCompletenessError(
            f"{len(problems)} disclosure problem(s): "
            + "; ".join(problems)
            + " — see src/domains/agents/drafts/disclosure.py."
        )
