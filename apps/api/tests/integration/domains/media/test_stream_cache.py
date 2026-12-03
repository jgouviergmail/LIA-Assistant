"""Frozen generations and the last complete snapshot survive partial/error refreshes."""

import json
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from src.domains.media.stream_admission import AdmissionAuthority
from src.domains.media.stream_cache import (
    OriginSnapshot,
    publish_origins,
    publish_snapshot,
    read_origins,
    read_snapshot,
)
from src.domains.media.stream_jobs import StreamJobKey
from src.domains.media.stream_models import (
    Observation,
    StreamSnapshot,
)
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


async def test_partial_generation_does_not_replace_complete_and_pages_keep_their_generation() -> (
    None
):
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    async with Redis.from_url(url, decode_responses=True) as cache:
        authority = AdmissionAuthority(cache, namespace=f"media:tmdb:proof:{uuid4()}")
        job = StreamJobKey(kind="catalogue", country="FR", language="fr", source=str(uuid4()))
        await authority.enqueue(job)
        state = json.loads(await cache.get(authority.state_key))
        state["ready_after"] = 0
        await cache.set(authority.state_key, json.dumps(state), ex=60)
        owner = await authority.take()
        assert owner is not None
        now = datetime.now(UTC)
        first = StreamSnapshot(
            generation=f"{owner.epoch}:{owner.fence}",
            country="FR",
            language="fr",
            published_at=now,
            dependencies=(Observation(observed_at=now, expires_at=now + timedelta(hours=1)),),
        )
        assert await publish_snapshot(authority, owner, first)
        assert (
            await read_snapshot(cache, country="FR", language="fr", generation=first.generation)
        ) == first
        partial = first.model_copy(
            update={
                "generation": f"{owner.epoch}:{owner.fence+1}",
                "failed_sources": ("netflix:movie:recent",),
            }
        )
        # A caller cannot invent another fence even while it owns a claim.
        assert not await publish_snapshot(authority, owner, partial)
        partial = first.model_copy(update={"failed_sources": ("netflix:movie:recent",)})
        # A generation is immutable, including when a duplicate builder changes its verdict.
        assert not await publish_snapshot(authority, owner, partial)
        assert (
            await read_snapshot(cache, country="FR", language="fr", generation=first.generation)
            == first
        )
        await authority.settle(owner, "failed")
        await authority.enqueue(job, explicit=True)
        newer = await authority.take()
        assert newer is not None
        partial = first.model_copy(
            update={
                "generation": f"{newer.epoch}:{newer.fence}",
                "failed_sources": ("netflix:movie:recent",),
            }
        )
        assert await publish_snapshot(authority, newer, partial)
        assert await read_snapshot(cache, country="FR", language="fr", complete=True) == first
        assert (
            await read_snapshot(cache, country="FR", language="fr", generation=partial.generation)
            == partial
        )
        assert not await publish_snapshot(authority, owner, first)


async def test_origin_publication_requires_its_retained_base_and_its_own_job_kind() -> None:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    async with Redis.from_url(url, decode_responses=True) as cache:
        authority = AdmissionAuthority(cache, namespace=f"media:tmdb:proof:{uuid4()}")
        await authority.enqueue(
            StreamJobKey(kind="origins", country="FR", language="fr", source="expired")
        )
        state = json.loads(await cache.get(authority.state_key))
        state["ready_after"] = 0
        await cache.set(authority.state_key, json.dumps(state), ex=60)
        owner = await authority.take()
        assert owner is not None
        projection = OriginSnapshot(
            generation="expired",
            revision=f"{owner.epoch}:{owner.fence}",
            facts=(),
            unread=0,
        )
        assert not await publish_origins(authority, owner, projection)
        now = datetime.now(UTC)
        base = StreamSnapshot(
            generation=f"{owner.epoch}:{owner.fence}",
            country="FR",
            language="fr",
            published_at=now,
            dependencies=(Observation(observed_at=now, expires_at=now + timedelta(hours=1)),),
        )
        assert not await publish_snapshot(authority, owner, base)
        assert await authority.settle(owner, "failed")
        await authority.enqueue(
            StreamJobKey(kind="catalogue", country="FR", language="fr", source=str(uuid4()))
        )
        catalogue_owner = await authority.take()
        assert catalogue_owner is not None
        base = base.model_copy(
            update={"generation": f"{catalogue_owner.epoch}:{catalogue_owner.fence}"}
        )
        assert await publish_snapshot(authority, catalogue_owner, base)
        assert await authority.settle(catalogue_owner, "succeeded")
        await authority.enqueue(
            StreamJobKey(kind="origins", country="FR", language="fr", source=base.generation)
        )
        origin_owner = await authority.take()
        assert origin_owner is not None
        projection = OriginSnapshot(
            generation=base.generation,
            revision=f"{origin_owner.epoch}:{origin_owner.fence}",
            facts=(),
            unread=0,
        )
        assert await publish_origins(authority, origin_owner, projection)
        assert await read_origins(cache, base, revision=projection.revision) == projection
