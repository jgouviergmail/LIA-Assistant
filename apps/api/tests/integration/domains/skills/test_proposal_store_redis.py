"""Integration: the skill proposal store against a real Redis (ADR-327).

The unit tests run the store on a double that knows nothing of Lua; this one
runs the save script itself — one waiting version per skill and discussion, the
cap, the eviction of the oldest, the pruning of expired members — and the
``KEEPTTL`` of an install, where a call the double accepts and Redis refuses
cannot stay green.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace

import pytest
from redis.asyncio import Redis

from src.core.conversation_execution import RunAdmission
from src.domains.skills.proposal_errors import ProposalCapacityReached
from src.domains.skills.proposals import (
    Displaced,
    ProposalStatus,
    ProposalStore,
    SkillProposal,
    index_key,
    proposal_key,
)
from src.infrastructure.streaming.run_admission import owned_execution
from tests.fixtures.conversation_executions import redis_client as redis_client
from tests.fixtures.conversation_executions import reserved as reserved

pytestmark = pytest.mark.integration


async def test_attempt_transition_is_atomic_owned_and_preserves_the_original_ttl(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    store = ProposalStore(redis_client)
    proposal = _proposal(reserved, uuid.uuid4().hex)
    await store.save(proposal, ttl_seconds=600, max_per_owner=2, now=time.time())
    key = proposal_key(owner, proposal.id)
    before = await redis_client.ttl(key)
    attempts = [
        replace(proposal, status="installing", attempt_id=uuid.uuid4().hex) for _ in range(2)
    ]
    results = await asyncio.gather(*(store.transition(proposal, attempt) for attempt in attempts))
    assert results.count(True) == 1
    winner = attempts[results.index(True)]
    loser = attempts[results.index(False)]
    assert not await store.transition(loser, replace(loser, status="unknown"))
    assert await store.transition(winner, replace(winner, status="unknown"))
    saved = await store.load(owner, proposal.id)
    assert saved and saved.status == "unknown" and saved.attempt_id == winner.attempt_id
    assert 0 < await redis_client.ttl(key) <= before
    with pytest.raises(ValueError):
        await store.transition(winner, replace(winner, owner_id=str(uuid.uuid4())))


@pytest.fixture(autouse=True)
async def authority(reserved: RunAdmission) -> AsyncIterator[None]:
    """Every proposal write has a real SQL admission and matching Redis grant."""
    async with owned_execution(reserved):
        yield


@pytest.fixture
async def owner(redis_client: Redis, reserved: RunAdmission) -> AsyncIterator[str]:
    owner_id = str(reserved.target.owner_id)
    yield owner_id
    keys = [key async for key in redis_client.scan_iter(f"skill_proposal*{owner_id}*")]
    if keys:
        await redis_client.delete(*keys)


def _proposal(
    admission: RunAdmission, proposal_id: str, *, name: str = "ma-skill"
) -> SkillProposal:
    return SkillProposal(
        id=proposal_id,
        owner_id=str(admission.target.owner_id),
        runtime_id=str(admission.target.runtime_id),
        name=name,
        description="Useful.",
        files={"SKILL.md": "manifest"},
        sizes={"SKILL.md": 8},
        created_at="2026-09-30T10:00:00+00:00",
        expires_at="2026-10-01T10:00:00+00:00",
        replaces=None,
        changes=None,
    )


async def _filed(redis: Redis, proposal: SkillProposal, *, expires: float) -> None:
    """File a proposal as it stands: another discussion's, or one past ``pending``.

    The store saves for the discussion being answered alone, and always pending.
    """
    await redis.set(proposal_key(proposal.owner_id, proposal.id), proposal.to_json(), ex=600)
    await redis.zadd(index_key(proposal.owner_id), {proposal.id: expires})


@pytest.mark.asyncio
async def test_the_oldest_live_proposal_makes_room(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    store = ProposalStore(redis_client)
    now = time.time()
    ids = [uuid.uuid4().hex for _ in range(3)]

    displaced = []
    for offset, proposal_id in enumerate(ids):
        displaced.append(
            await store.save(
                _proposal(reserved, proposal_id, name=f"skill-{offset}"),
                ttl_seconds=600,
                max_per_owner=2,
                now=now + offset,
            )
        )

    assert displaced == [Displaced(0, 0), Displaced(0, 0), Displaced(superseded=0, evicted=1)]
    assert await store.load(owner, ids[0]) is None
    assert await store.load(owner, ids[1]) is not None
    assert await store.load(owner, ids[2]) is not None
    assert await redis_client.zcard(index_key(owner)) == 2


@pytest.mark.asyncio
async def test_an_expired_member_never_costs_a_live_one_its_place(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    store = ProposalStore(redis_client)
    now = time.time()
    first, second = uuid.uuid4().hex, uuid.uuid4().hex
    await store.save(
        _proposal(reserved, first, name="une-autre"), ttl_seconds=60, max_per_owner=1, now=now
    )

    # Saved as if 61 s later: the first one's index member has expired.
    displaced = await store.save(
        _proposal(reserved, second), ttl_seconds=60, max_per_owner=1, now=now + 61
    )

    assert displaced == Displaced(0, 0), "an expired member was counted as a live proposal"
    assert await redis_client.zrange(index_key(owner), 0, -1) == [second]


class TestOneWaitingVersionPerSkillAndDiscussion:
    """The answer that wrote a skill twice left two cards of one name (2026-12-24)."""

    async def test_a_newer_version_takes_the_place_of_the_one_still_waiting(
        self, redis_client: Redis, owner: str, reserved: RunAdmission
    ) -> None:
        store = ProposalStore(redis_client)
        now = time.time()
        first, other, second = (uuid.uuid4().hex for _ in range(3))
        await store.save(_proposal(reserved, first), ttl_seconds=600, max_per_owner=5, now=now)
        await store.save(
            _proposal(reserved, other, name="une-autre"),
            ttl_seconds=600,
            max_per_owner=5,
            now=now + 1,
        )

        displaced = await store.save(
            _proposal(reserved, second), ttl_seconds=600, max_per_owner=5, now=now + 2
        )

        assert displaced == Displaced(superseded=1, evicted=0)
        assert await store.load(owner, first) is None, "its card can no longer install it"
        assert await redis_client.zrange(index_key(owner), 0, -1) == [other, second]
        assert {proposal.id for proposal in await store.pending(owner)} == {other, second}

    async def test_another_discussions_version_still_waits(
        self, redis_client: Redis, owner: str, reserved: RunAdmission
    ) -> None:
        """Its card is under another answer: nothing said there takes it back.

        A record that names no discussion (older than the runtimes) is nobody's here.
        """
        store = ProposalStore(redis_client)
        now = time.time()
        elsewhere = replace(_proposal(reserved, uuid.uuid4().hex), runtime_id=str(uuid.uuid4()))
        unnamed = replace(_proposal(reserved, uuid.uuid4().hex), runtime_id=None)
        for waiting in (elsewhere, unnamed):
            await _filed(redis_client, waiting, expires=now + 600)

        displaced = await store.save(
            _proposal(reserved, uuid.uuid4().hex), ttl_seconds=600, max_per_owner=5, now=now
        )

        assert displaced == Displaced(0, 0)
        for waiting in (elsewhere, unnamed):
            assert await store.load(owner, waiting.id) == waiting

    @pytest.mark.parametrize("status", ["installing", "unknown", "installed"])
    async def test_a_version_past_waiting_is_left_as_it_is(
        self, redis_client: Redis, owner: str, reserved: RunAdmission, status: ProposalStatus
    ) -> None:
        """An install under way keeps its record: its outcome is written there."""
        store = ProposalStore(redis_client)
        now = time.time()
        past = replace(
            _proposal(reserved, uuid.uuid4().hex), status=status, attempt_id=uuid.uuid4().hex
        )
        await _filed(redis_client, past, expires=now + 600)

        displaced = await store.save(
            _proposal(reserved, uuid.uuid4().hex), ttl_seconds=600, max_per_owner=5, now=now
        )

        assert displaced == Displaced(0, 0)
        assert await store.load(owner, past.id) == past

    async def test_the_version_it_replaces_frees_its_place_before_anyone_is_evicted(
        self, redis_client: Redis, owner: str, reserved: RunAdmission
    ) -> None:
        store = ProposalStore(redis_client)
        now = time.time()
        oldest, first, second = (uuid.uuid4().hex for _ in range(3))
        await store.save(
            _proposal(reserved, oldest, name="une-autre"), ttl_seconds=600, max_per_owner=2, now=now
        )
        await store.save(_proposal(reserved, first), ttl_seconds=600, max_per_owner=2, now=now + 1)

        displaced = await store.save(
            _proposal(reserved, second), ttl_seconds=600, max_per_owner=2, now=now + 2
        )

        assert displaced == Displaced(superseded=1, evicted=0)
        assert await redis_client.zrange(index_key(owner), 0, -1) == [oldest, second]

    async def test_a_refusal_for_lack_of_room_removes_nothing(
        self, redis_client: Redis, owner: str, reserved: RunAdmission
    ) -> None:
        """Two installs under way fill the account: the version waiting beside them stays."""
        store = ProposalStore(redis_client)
        now = time.time()
        waiting = _proposal(reserved, uuid.uuid4().hex)
        under_way = [
            replace(
                _proposal(reserved, uuid.uuid4().hex, name=f"en-cours-{number}"),
                status="installing",
                attempt_id=uuid.uuid4().hex,
            )
            for number in range(2)
        ]
        for proposal in (waiting, *under_way):
            await _filed(redis_client, proposal, expires=now + 600)

        with pytest.raises(ProposalCapacityReached):
            await store.save(
                _proposal(reserved, uuid.uuid4().hex), ttl_seconds=600, max_per_owner=2, now=now
            )

        assert await store.load(owner, waiting.id) == waiting
        assert await redis_client.zcard(index_key(owner)) == 3


@pytest.mark.asyncio
async def test_a_record_already_there_is_never_overwritten(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    store = ProposalStore(redis_client)
    proposal = _proposal(reserved, uuid.uuid4().hex)
    await store.save(proposal, ttl_seconds=600, max_per_owner=5, now=time.time())

    with pytest.raises(ValueError, match="not writable"):
        await store.save(
            replace(proposal, description="Something else."),
            ttl_seconds=600,
            max_per_owner=5,
            now=time.time(),
        )

    assert await store.load(owner, proposal.id) == proposal


@pytest.mark.asyncio
async def test_a_proposal_lives_its_ttl_and_the_install_keeps_it(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    store = ProposalStore(redis_client)
    proposal = _proposal(reserved, uuid.uuid4().hex)
    await store.save(proposal, ttl_seconds=600, max_per_owner=5, now=time.time())
    ttl_before = await redis_client.ttl(proposal_key(owner, proposal.id))

    assert await store.mark_installed(proposal) is True

    ttl_after = await redis_client.ttl(proposal_key(owner, proposal.id))
    assert 0 < ttl_after <= ttl_before <= 600
    stored = await store.load(owner, proposal.id)
    assert stored is not None and stored.status == "installed" and stored.files == {}


@pytest.mark.asyncio
async def test_an_install_on_an_expired_proposal_writes_nothing(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    store = ProposalStore(redis_client)
    proposal = _proposal(reserved, uuid.uuid4().hex)

    assert await store.mark_installed(proposal) is False
    assert await redis_client.exists(proposal_key(owner, proposal.id)) == 0


@pytest.mark.asyncio
async def test_another_account_never_reads_it(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    store = ProposalStore(redis_client)
    proposal = _proposal(reserved, uuid.uuid4().hex)
    await store.save(proposal, ttl_seconds=600, max_per_owner=5, now=time.time())

    assert await store.load(str(uuid.uuid4()), proposal.id) is None
    assert await store.load(owner, proposal.id) == proposal


@pytest.mark.asyncio
async def test_the_pending_proposals_are_listed_newest_first_through_the_real_index(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    """What waits for the person, where no card is drawn (ADR-327 amendment 2026-12-24)."""
    store = ProposalStore(redis_client)
    now = time.time()
    morning, installed, noon = (uuid.uuid4().hex for _ in range(3))
    # Saved in an order that is not the order of their dates.
    dated = {
        noon: "2026-12-24T12:00:00+00:00",
        morning: "2026-12-24T08:00:00+00:00",
        installed: "2026-12-24T09:00:00+00:00",
    }
    proposals = {
        proposal_id: replace(
            _proposal(reserved, proposal_id, name=f"skill-{proposal_id[:8]}"), created_at=created_at
        )
        for proposal_id, created_at in dated.items()
    }
    for offset, proposal in enumerate(proposals.values()):
        await store.save(proposal, ttl_seconds=600, max_per_owner=5, now=now + offset)
    assert await store.mark_installed(proposals[installed]) is True

    listed = await store.pending(owner)

    assert [proposal.id for proposal in listed] == [noon, morning]
    assert all(proposal.files == {"SKILL.md": "manifest"} for proposal in listed)
    assert await store.pending(str(uuid.uuid4())) == [], "another account reads nothing"


@pytest.mark.asyncio
async def test_a_proposal_past_its_lifetime_is_no_longer_pending(
    redis_client: Redis, owner: str, reserved: RunAdmission
) -> None:
    """Redis drops the record at its TTL; the index keeps its member until the next save."""
    store = ProposalStore(redis_client)
    now = time.time()
    short_lived, kept = uuid.uuid4().hex, uuid.uuid4().hex
    await store.save(
        _proposal(reserved, short_lived, name="ephemere"), ttl_seconds=1, max_per_owner=5, now=now
    )
    await store.save(_proposal(reserved, kept), ttl_seconds=600, max_per_owner=5, now=now)

    await asyncio.sleep(1.5)

    assert await redis_client.zcard(index_key(owner)) == 2, "the index still names both"
    assert [proposal.id for proposal in await store.pending(owner)] == [kept]
