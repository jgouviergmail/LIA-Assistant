"""An independently spawned observation owner, controlled by a test-owned pipe."""

import asyncio
from dataclasses import dataclass
from multiprocessing.connection import Connection
from uuid import uuid4

from redis.asyncio import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from src.infrastructure.debug_observation.control import ObservationController
from src.infrastructure.debug_observation.presence import PresenceStore


@dataclass(frozen=True)
class WorkerStatus:
    """Only measured activity, never a business object, crosses the test pipe."""

    active: bool
    queued: int
    factories: int
    running: bool


class LossyController(ObservationController):
    """Fault injection at control-message receipt; Redis and deadlines remain real."""

    lose_control = False

    async def _refresh(self, store: PresenceStore, member: str) -> None:
        if not self.lose_control:
            await super()._refresh(store, member)


async def _serve(pipe: Connection, url: str, prefix: str, name: str) -> None:
    def make_store() -> PresenceStore:
        return PresenceStore(
            Redis.from_url(
                url,
                decode_responses=True,
                client_name=name,
                socket_connect_timeout=0.5,
                retry=Retry(NoBackoff(), 0),
            ),
            prefix=prefix,
        )

    controller = LossyController(make_store)
    producer = str(uuid4())
    factories = 0

    def capture() -> tuple[str, str, int]:
        nonlocal factories
        factories += 1
        return ('{"observed":true}', producer, factories)

    pipe.send(WorkerStatus(False, 0, 0, False))
    try:
        while True:
            command = await asyncio.to_thread(pipe.recv)
            assert isinstance(command, tuple) and len(command) == 3
            action, owner, scope = command
            assert isinstance(owner, str) and isinstance(scope, str)
            if action == "stop":
                return
            if action == "wake":
                controller.wake()
                async with asyncio.timeout(3):
                    while not controller.active(owner, scope):
                        await asyncio.sleep(0.005)
            elif action == "capture":
                controller.capture(owner, scope, capture)
            elif action == "lose_control":
                controller.lose_control = True
            elif action == "settled":
                async with asyncio.timeout(6):
                    while controller.task is not None:
                        await asyncio.sleep(0.005)
            pipe.send(
                WorkerStatus(
                    controller.active(owner, scope),
                    controller.queue_size,
                    factories,
                    controller.task is not None,
                )
            )
    finally:
        await controller.stop()
        pipe.close()


def observation_worker(pipe: Connection, url: str, prefix: str, name: str) -> None:
    """Spawn entry point: one event loop owns every diagnostic resource."""
    asyncio.run(_serve(pipe, url, prefix, name))
