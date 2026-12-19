"""Wake-only worker owner, dormant until a visible viewer attaches.

The cache bus calls wake() synchronously. A temporary subscriber then owns a
bounded mirror and fair drain. Neither a producer nor the cache bus awaits it.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from threading import get_ident
from time import monotonic

import structlog

from src.core.constants import (
    DEBUG_OBSERVATION_BUFFER_BYTES,
    DEBUG_OBSERVATION_EVENT_BYTES,
    DEBUG_OBSERVATION_QUEUE_EVENTS,
)
from src.core.debug_observation import install_observer, is_jev_scope
from src.infrastructure.async_utils import cancel_and_join, finish_owned_task
from src.infrastructure.debug_observation.presence import Lease, Presence, PresenceStore, text_reply
from src.infrastructure.debug_observation.transport import new_store

logger = structlog.get_logger(__name__)
Scope = tuple[str, str]
Freeze = Callable[[], tuple[str, str, int]]
NativeWriter = Callable[[PresenceStore, Lease, str], Awaitable[bool]]


@dataclass(frozen=True, slots=True)
class _Pending:
    body: str
    producer: str
    sequence: int
    size: int
    admin_only: bool


class ObservationController:
    """All tasks and resources belong to this worker and end with its last lease."""

    def __init__(
        self,
        make_store: Callable[[], PresenceStore] = new_store,
        *,
        max_events: int = DEBUG_OBSERVATION_QUEUE_EVENTS,
    ) -> None:
        self.make_store = make_store
        self.owner_thread = get_ident()
        self.native_writer: NativeWriter | None = None
        self.max_events = max_events
        self.task: asyncio.Task[None] | None = None
        self.presences: dict[str, Presence] = {}
        self.scopes: dict[Scope, float] = {}
        self.admin_scopes: dict[Scope, float] = {}
        self.queues: OrderedDict[Scope, deque[_Pending]] = OrderedDict()
        self.queue_size = 0
        self.queue_bytes = 0
        self.ready = asyncio.Event()
        self.disposed = False
        self.closing = False
        self.restart_requested = False
        self.dropped = 0
        self.pending_drops: dict[Scope, int] = {}

    def wake(self) -> None:
        """Constant work on the existing bus; never wait for the observer."""
        if self.disposed:
            return
        if self.task is None or self.task.done():
            self.restart_requested = False
            self.task = asyncio.create_task(self._run(), name="debug-observation")
        elif self.closing:
            self.restart_requested = True

    @property
    def listening(self) -> bool:
        """The dormant gate needs no clock, identity formatting or source lookup."""
        return bool(self.scopes)

    def active(self, owner: str, scope: str, *, admin_only: bool = False) -> bool:
        """Dormant business-side gate: a single local lookup, no I/O or scanning."""
        scopes = self.admin_scopes if admin_only else self.scopes
        return (
            not self.disposed
            and get_ident() == self.owner_thread
            and monotonic() < scopes.get((owner, scope), 0.0)
        )

    def index_scopes(self) -> None:
        """Rebuild only when control changes, never while handling a business fact."""
        scopes: dict[Scope, float] = {}
        admin_scopes: dict[Scope, float] = {}
        for presence in self.presences.values():
            key = (presence.owner, presence.scope)
            scopes[key] = max(scopes.get(key, 0), presence.deadline)
            if presence.admin:
                admin_scopes[key] = max(admin_scopes.get(key, 0), presence.deadline)
        self.scopes = scopes
        self.admin_scopes = admin_scopes

    def _has_room(self, scope: Scope) -> bool:
        local_limit = max(1, self.max_events // max(1, len(self.scopes)))
        return (
            self.queue_size < self.max_events
            and len(self.queues.get(scope, ())) < local_limit
            and self.queue_bytes <= DEBUG_OBSERVATION_BUFFER_BYTES - DEBUG_OBSERVATION_EVENT_BYTES
        )

    def capture(self, owner: str, scope: str, freeze: Freeze, *, admin_only: bool = False) -> bool:
        """Freeze now, before the producer mutates its data; never retain its factory."""
        key = (owner, scope)
        if not self.active(owner, scope, admin_only=admin_only):
            return False
        if not self._has_room(key):
            self._drop(key)
            return False
        try:
            body, producer, sequence = freeze()
            if len(body) > DEBUG_OBSERVATION_EVENT_BYTES:
                self._drop(key)
                return False
            size = len(body.encode("utf-8"))
            if size > DEBUG_OBSERVATION_EVENT_BYTES:
                self._drop(key)
                return False
            self.queues.setdefault(key, deque()).append(
                _Pending(body, producer, sequence, size, admin_only)
            )
            self.queue_size += 1
            self.queue_bytes += size
            self.ready.set()
            return True
        except Exception:
            # Optional projections must never change the caller's business result.
            self._drop(key)
            return False

    def _drop(self, scope: Scope) -> None:
        self.dropped += 1
        self.pending_drops[scope] = self.pending_drops.get(scope, 0) + 1
        self.ready.set()

    def _take(self) -> tuple[Scope, _Pending | None, int]:
        entry = None
        if self.queues:
            scope, pending = self.queues.popitem(last=False)
            entry = pending.popleft()
            self.queue_size -= 1
            self.queue_bytes -= entry.size
            if pending:
                self.queues[scope] = pending
        else:
            scope = next(iter(self.pending_drops))
        drops = self.pending_drops.pop(scope, 0)
        if not self.queues and not self.pending_drops:
            self.ready.clear()
        return scope, entry, drops

    async def _drain(self, store: PresenceStore) -> None:
        while True:
            await self.ready.wait()
            scope, entry, drops = self._take()
            native_delivered = False
            for member, presence in tuple(self.presences.items()):
                if scope != (presence.owner, presence.scope) or monotonic() >= presence.deadline:
                    continue
                viewer = Lease(
                    member.split(":", 1)[1], presence.owner, "", presence.scope, presence.admin
                )
                if drops:
                    await store.note_dropped(viewer, drops)
                if not native_delivered:
                    native_delivered = await self._deliver(store, viewer, entry)

    async def _deliver(
        self,
        store: PresenceStore,
        viewer: Lease,
        entry: _Pending | None,
    ) -> bool:
        if entry is None or (entry.admin_only and not viewer.admin):
            return False
        if is_jev_scope(viewer.scope):
            return (
                await self.native_writer(store, viewer, entry.body)
                if self.native_writer is not None
                else False
            )
        await store.emit(
            viewer,
            entry.producer,
            entry.sequence,
            entry.body,
            admin_only=entry.admin_only,
        )
        return False

    async def _listen(self, store: PresenceStore) -> None:
        pubsub = store.client.pubsub()
        try:
            await pubsub.subscribe(store.control_channel)
            self.presences = await store.snapshot()
            self.index_scopes()
            while True:
                if not self.presences:
                    self.closing = True
                    self.presences = await store.snapshot()
                    self.index_scopes()
                    if not self.presences:
                        return
                    self.closing = False
                    self.restart_requested = False
                nearest = min(p.deadline for p in self.presences.values())
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=max(0.001, nearest - monotonic()),
                )
                if message and message["type"] == "message":
                    await self._refresh(store, text_reply(message["data"]))
                now = monotonic()
                self.presences = {key: p for key, p in self.presences.items() if now < p.deadline}
                self.index_scopes()
        finally:
            await finish_owned_task(asyncio.create_task(pubsub.aclose()))

    async def _refresh(self, store: PresenceStore, member: str) -> None:
        if len(member) > 128 or member.count(":") != 1:
            return
        fresh = await store.read(member)
        old = self.presences.get(member)
        if fresh is None:
            self.presences.pop(member, None)
        elif old is None or fresh.version > old.version:
            self.presences[member] = fresh

    async def _run(self) -> None:
        store = None
        try:
            store = self.make_store()
            async with asyncio.TaskGroup() as group:
                drain = group.create_task(self._drain(store))
                try:
                    await self._listen(store)
                finally:
                    drain.cancel()
        except Exception as exc:
            logger.debug("debug_observation_unavailable", error_type=type(exc).__name__)
        finally:
            self.closing = True
            self.presences.clear()
            self.scopes = {}
            self.admin_scopes.clear()
            self.queues.clear()
            self.pending_drops.clear()
            self.queue_size = self.queue_bytes = 0
            self.ready.clear()
            try:
                if store is not None:
                    await finish_owned_task(asyncio.create_task(store.client.aclose()))
            finally:
                self.task = None
                self.closing = False
                if self.restart_requested:
                    self.wake()

    async def stop(self) -> None:
        """Final owner disposal precedes cancellation; stale wakes cannot resurrect it."""
        self.disposed = True
        self.restart_requested = False
        self.scopes = {}
        self.admin_scopes.clear()
        if self.task is not None:
            await cancel_and_join(self.task)
        self.presences.clear()
        self.queues.clear()
        self.pending_drops.clear()
        self.queue_size = self.queue_bytes = 0
        self.ready.clear()


controller = ObservationController()


def wake_observers() -> None:
    """The only shared-bus entry point; no diagnostic work runs inline here."""
    controller.wake()


def prepare_observers(native_writer: NativeWriter | None = None) -> None:
    """Prepare a fresh owner on lifespan restart without opening any resource."""
    global controller
    if controller.disposed:
        controller = ObservationController()
    controller.native_writer = native_writer
    install_observer(controller)


async def stop_observers() -> None:
    """Dispose before the bus stops so late callbacks cannot restart observation."""
    await controller.stop()
    install_observer(None)
