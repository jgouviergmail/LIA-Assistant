"""Owner-checked atomic visibility leases, with conservative local deadlines."""

from __future__ import annotations

from dataclasses import dataclass
from secrets import compare_digest
from time import monotonic
from typing import Literal

from pydantic import BaseModel, Field
from redis.asyncio import Redis

from src.core.constants import (
    DEBUG_OBSERVATION_BUFFER_BYTES,
    DEBUG_OBSERVATION_BUFFER_EVENTS,
    DEBUG_OBSERVATION_CREATE_GLOBAL,
    DEBUG_OBSERVATION_CREATE_PER_ACCOUNT,
    DEBUG_OBSERVATION_EVENT_BYTES,
    DEBUG_OBSERVATION_LEASE_MS_DEFAULT,
    DEBUG_OBSERVATION_MAX_PER_ACCOUNT_DEFAULT,
    DEBUG_OBSERVATION_MAX_VIEWERS_DEFAULT,
    DEBUG_OBSERVATION_PRODUCERS,
    DEBUG_OBSERVATION_RENEW_MS_DEFAULT,
    REDIS_CHANNEL_CACHE_INVALIDATION,
    REDIS_KEY_DEBUG_OBSERVATION_PREFIX,
)
from src.infrastructure.debug_observation._scripts import CONTROL, DROPPED, PUBLISH, READ, SNAPSHOT

Operation = Literal["reserve", "activate", "renew", "close"]


def text_reply(value: object) -> str:
    """Validate the SDK's untyped response at the transport boundary."""
    if isinstance(value, bytes):
        return value.decode("utf-8")
    if isinstance(value, str):
        return value
    raise ValueError("Invalid observation response type")


@dataclass(frozen=True, slots=True)
class Lease:
    """Private viewer capability, created server-side; never published on a bus."""

    id: str
    owner: str
    token: str
    scope: str
    admin: bool = False

    @property
    def member(self) -> str:
        """The owner segment makes account deletion discover the ephemeral keys."""
        return f"{self.owner}:{self.id}"


@dataclass(frozen=True, slots=True)
class Presence:
    """A mirror cannot outlive the authority read at its sampled starting instant."""

    owner: str
    scope: str
    version: int
    deadline: float
    admin: bool


class _PresenceReply(BaseModel):
    """Internal Redis response, without the capability secret."""

    member: str = Field(default="", description="Owner and viewer coordinates.")
    owner: str = Field(description="Account owning the viewer.")
    scope: str = Field(description="Capture kind and discussion generation.")
    version: int = Field(ge=1, description="Strictly increasing authority revision.")
    ttl: int = Field(gt=0, description="Redis remaining lease milliseconds.")
    admin: bool = Field(description="Whether scripts may be shown to this viewer.")


class _LeaseReply(BaseModel):
    """Private lease record, parsed only on authenticated control requests."""

    owner: str = Field(description="Account owning the viewer.")
    token: str = Field(description="Private capability nonce.")
    scope: str = Field(description="Immutable capture scope.")
    admin: str = Field(description="Server-written privilege flag.")
    phase: Literal["pending", "active", "closed"] = Field(description="Current lease phase.")


class PresenceStore:
    """Short Redis operations; caller owns and closes the dedicated client."""

    def __init__(
        self,
        client: Redis,
        *,
        prefix: str = REDIS_KEY_DEBUG_OBSERVATION_PREFIX,
        lease_ms: int = DEBUG_OBSERVATION_LEASE_MS_DEFAULT,
        wake_ms: int = DEBUG_OBSERVATION_RENEW_MS_DEFAULT,
        maximum: int = DEBUG_OBSERVATION_MAX_VIEWERS_DEFAULT,
        per_owner: int = DEBUG_OBSERVATION_MAX_PER_ACCOUNT_DEFAULT,
    ) -> None:
        self.client = client
        self.prefix = prefix
        self.lease_ms = lease_ms
        self.wake_ms = wake_ms
        self.maximum = maximum
        self.per_owner = per_owner

    @property
    def control_channel(self) -> str:
        """Private control channel; only observed members, never event payloads."""
        return f"{self.prefix}:control"

    def key(self, member: str) -> str:
        """Authoritative lease key."""
        return f"{self.prefix}:lease:{member}"

    def feed_key(self, member: str) -> str:
        """Bounded ephemeral feed key."""
        return f"{self.prefix}:feed:{member}"

    def size_key(self, member: str) -> str:
        """Exact retained byte and dropped-event counts."""
        return f"{self.prefix}:size:{member}"

    async def change(
        self,
        lease: Lease,
        operation: Operation,
        sequence: int = 1,
        *,
        per_owner: int | None = None,
        operation_id: str | None = None,
    ) -> str:
        """One atomic transition; duplicate renewal never extends a deadline."""
        member = lease.member
        reply = await self.client.eval(
            CONTROL,
            10,
            self.key(member),
            f"{self.prefix}:index",
            f"{self.prefix}:wake",
            f"{self.prefix}:reservations",
            self.feed_key(member),
            f"{self.prefix}:seen:{member}",
            self.size_key(member),
            f"{self.prefix}:operation:{lease.owner}:{operation_id or lease.id}",
            f"{self.prefix}:rate:{lease.owner}",
            f"{self.prefix}:global-rate",
            member,
            lease.owner,
            lease.token,
            lease.scope,
            operation,
            sequence,
            self.lease_ms,
            self.wake_ms,
            self.control_channel,
            REDIS_CHANNEL_CACHE_INVALIDATION,
            self.maximum,
            f"{self.prefix}:lease:",
            self.per_owner if per_owner is None else per_owner,
            int(lease.admin),
            DEBUG_OBSERVATION_CREATE_PER_ACCOUNT,
            DEBUG_OBSERVATION_CREATE_GLOBAL,
        )
        return text_reply(reply)

    async def reserve(self, lease: Lease, operation_id: str) -> Lease | None:
        """Retry a lost creation response without creating a second capture identity."""
        result = await self.change(lease, "reserve", operation_id=operation_id)
        if result == "reserved":
            return lease
        if not result.startswith("existing:"):
            return None
        member = result.removeprefix("existing:")
        if not member.startswith(f"{lease.owner}:"):
            return None
        raw: object = await self.client.hgetall(self.key(member))
        if not raw:
            return None
        row = _LeaseReply.model_validate(raw)
        if row.phase == "closed" or row.scope != lease.scope or row.owner != lease.owner:
            return None
        return Lease(member.split(":", 1)[1], row.owner, row.token, row.scope, row.admin == "1")

    async def authorize(self, owner: str, viewer_id: str, token: str) -> Lease | None:
        """An identifier alone grants nothing; the account and nonce must both match."""
        raw: object = await self.client.hgetall(self.key(f"{owner}:{viewer_id}"))
        if not raw:
            return None
        row = _LeaseReply.model_validate(raw)
        if row.owner != owner or not compare_digest(row.token, token):
            return None
        return Lease(viewer_id, row.owner, row.token, row.scope, row.admin == "1")

    def _presence(self, row: _PresenceReply, started: float) -> Presence | None:
        deadline = started + min(row.ttl, self.lease_ms) / 1000
        if monotonic() >= deadline:
            return None
        return Presence(row.owner, row.scope, row.version, deadline, row.admin)

    async def read(self, member: str) -> Presence | None:
        """Read one authoritative lease; sample time BEFORE the network wait."""
        started = monotonic()
        raw = text_reply(await self.client.eval(READ, 1, self.key(member)))
        if raw == "null":
            return None
        return self._presence(_PresenceReply.model_validate_json(raw), started)

    async def snapshot(self) -> dict[str, Presence]:
        """Bootstrap only; renewals use read(), never a complete index scan."""
        started = monotonic()
        rows: object = await self.client.eval(
            SNAPSHOT,
            1,
            f"{self.prefix}:index",
            f"{self.prefix}:lease:",
            self.maximum,
        )
        if not isinstance(rows, list):
            raise ValueError("Invalid observation snapshot")
        result: dict[str, Presence] = {}
        for raw in rows:
            row = _PresenceReply.model_validate_json(text_reply(raw))
            presence = self._presence(row, started)
            if presence is not None:
                result[row.member] = presence
        return result

    async def emit(
        self,
        lease: Lease,
        producer: str,
        sequence: int,
        body: str,
        *,
        max_events: int = DEBUG_OBSERVATION_BUFFER_EVENTS,
        admin_only: bool = False,
    ) -> str:
        """Publish only while authority still holds, even if a mirror is stale."""
        member = lease.member
        return text_reply(
            await self.client.eval(
                PUBLISH,
                4,
                self.key(member),
                self.feed_key(member),
                f"{self.prefix}:seen:{member}",
                self.size_key(member),
                lease.owner,
                lease.scope,
                body,
                producer,
                sequence,
                DEBUG_OBSERVATION_EVENT_BYTES,
                max_events,
                DEBUG_OBSERVATION_BUFFER_BYTES,
                DEBUG_OBSERVATION_PRODUCERS,
                int(admin_only),
            )
        )

    async def note_dropped(self, lease: Lease, count: int) -> int:
        """Publish the loss count only to the same still-authorized observation."""
        result: object = await self.client.eval(
            DROPPED,
            2,
            self.key(lease.member),
            self.size_key(lease.member),
            lease.owner,
            lease.scope,
            count,
        )
        if not isinstance(result, int):
            raise ValueError("Invalid observation loss count")
        return result
