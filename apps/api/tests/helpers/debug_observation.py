"""A real observation scope with a counted, resource-free sink for behavioral proofs."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from uuid import UUID

from src.core.conversation_source import InvocationSource, conversation_source_scope
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.debug_observation import (
    ObservationEvent,
    install_observer,
)

_DEFAULT_OWNER = UUID(int=1)


class ObservationProbe:
    """The observer owns detached wire facts, never the producer's objects."""

    def __init__(self) -> None:
        self.visible = True
        self.admin = True
        self.bodies: list[str] = []
        #: The (owner, scope) each copy was offered under, in order.
        self.captures: list[tuple[str, str]] = []

    @property
    def listening(self) -> bool:
        return self.visible

    @property
    def events(self) -> list[ObservationEvent]:
        return [ObservationEvent.model_validate_json(body) for body in self.bodies]

    def active(self, owner: str, scope: str, *, admin_only: bool = False) -> bool:
        return self.visible and (not admin_only or self.admin)

    def capture(
        self,
        owner: str,
        scope: str,
        freeze: Callable[[], tuple[str, str, int]],
        *,
        admin_only: bool = False,
    ) -> bool:
        if not self.active(owner, scope, admin_only=admin_only):
            return False
        self.bodies.append(freeze()[0])
        self.captures.append((owner, scope))
        return True


@contextmanager
def observing(
    run_id: str = "run", *, owner_id: UUID = _DEFAULT_OWNER
) -> Iterator[ObservationProbe]:
    """Install the same immutable identity the admitted background producer binds."""
    probe = ObservationProbe()
    target = ConversationRef(owner_id, UUID(int=2), ConversationKind.MAIN, 1, UUID(int=3))
    install_observer(probe)
    try:
        with conversation_source_scope(InvocationSource(target, run_id, "stream")):
            yield probe
    finally:
        install_observer(None)
