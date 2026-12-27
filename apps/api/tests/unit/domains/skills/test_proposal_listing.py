"""The proposals of an account that still wait for the person (ADR-327 amendment 2026-12-24).

A skill written in the chat waits on a card. Where no card is drawn the person
installs it by asking, so the assistant must be able to say what is waiting:
the account's ``pending`` proposals, read through its index, newest first. A
proposal installed, installing or of unknown outcome is not waiting; one whose
record expired is gone though its index member lingers until the next save.

The index itself — the real script, the real expiry — is proven on a real Redis
(``tests/integration/domains/skills/test_proposal_store_redis.py``).
"""

from __future__ import annotations

from uuid import UUID

import pytest

from src.domains.skills import proposal_service
from src.domains.skills.proposal_errors import UNAVAILABLE, ProposalRefusal
from src.domains.skills.proposals import (
    ProposalChanges,
    ProposalStatus,
    ProposalStore,
    SkillProposal,
    index_key,
    proposal_key,
)

pytestmark = pytest.mark.unit

OWNER = UUID("11111111-1111-1111-1111-111111111111")
OTHER = UUID("22222222-2222-2222-2222-222222222222")
RUNTIME = "33333333-3333-3333-3333-333333333333"


class IndexedRedis:
    """What the listing asks of the cache: a sorted index, and several records at once."""

    def __init__(self) -> None:
        self.records: dict[str, str] = {}
        self.indexes: dict[str, dict[str, float]] = {}
        self.fail = False

    async def zrange(self, key: str, start: int, end: int) -> list[str]:
        if self.fail:
            raise ConnectionError("down")
        assert (start, end) == (0, -1), "the listing reads the whole index"
        members = self.indexes.get(key, {})
        return sorted(members, key=lambda member: (members[member], member))

    async def mget(self, keys: list[str]) -> list[str | None]:
        if self.fail:
            raise ConnectionError("down")
        # A real server refuses MGET with no key (wrong number of arguments).
        assert keys, "MGET with no key is an error on a real server"
        return [self.records.get(key) for key in keys]


def _proposal(
    owner: UUID,
    name: str,
    proposal_id: str,
    *,
    status: ProposalStatus = "pending",
    created_at: str = "2026-12-24T10:00:00+00:00",
    files: dict[str, str] | None = None,
    replaces: str | None = None,
    changes: ProposalChanges | None = None,
    runtime_id: str = RUNTIME,
) -> SkillProposal:
    """A proposal as ``propose`` keeps it: its files, and their sizes in UTF-8 bytes."""
    package = files if files is not None else {"SKILL.md": f"---\nname: {name}\n---\n"}
    return SkillProposal(
        id=proposal_id,
        owner_id=str(owner),
        name=name,
        description=f"What {name} does.",
        # An installed proposal no longer needs its contents; its sizes stay.
        files={} if status == "installed" else dict(package),
        sizes={path: len(text.encode("utf-8")) for path, text in package.items()},
        created_at=created_at,
        expires_at="2026-12-25T10:00:00+00:00",
        replaces=replaces,
        changes=changes,
        status=status,
        runtime_id=runtime_id,
    )


def _kept(redis: IndexedRedis, proposal: SkillProposal, *, expires: float = 1_000.0) -> None:
    """File a proposal as the save script does: its record, and its member in the index."""
    redis.records[proposal_key(proposal.owner_id, proposal.id)] = proposal.to_json()
    redis.indexes.setdefault(index_key(proposal.owner_id), {})[proposal.id] = expires


@pytest.fixture
def redis() -> IndexedRedis:
    return IndexedRedis()


class TestStore:
    async def test_only_pending_proposals_of_the_account_are_listed(
        self, redis: IndexedRedis
    ) -> None:
        _kept(redis, _proposal(OWNER, "notes", "a" * 32))
        _kept(redis, _proposal(OWNER, "ancien", "b" * 32, status="installed"))
        _kept(redis, _proposal(OWNER, "en-cours", "c" * 32, status="installing"))
        _kept(redis, _proposal(OWNER, "incertain", "d" * 32, status="unknown"))
        _kept(redis, _proposal(OTHER, "ailleurs", "e" * 32))

        listed = await ProposalStore(redis).pending(str(OWNER))

        assert [proposal.name for proposal in listed] == ["notes"]

    async def test_the_newest_proposal_comes_first_whatever_the_index_says(
        self, redis: IndexedRedis
    ) -> None:
        """A proposal kept under a longer lifetime expires later without being newer.

        The index reads « midi-pile, midi, matin » one way and « matin, midi,
        midi-pile » the other: neither is the order of the proposals' dates.
        """
        _kept(
            redis,
            _proposal(OWNER, "matin", "a" * 32, created_at="2026-12-24T08:00:00+00:00"),
            expires=9_000.0,
        )
        _kept(
            redis,
            _proposal(OWNER, "midi", "c" * 32, created_at="2026-12-24T12:00:00.250000+00:00"),
            expires=5_000.0,
        )
        _kept(
            redis,
            _proposal(OWNER, "midi-pile", "b" * 32, created_at="2026-12-24T12:00:00+00:00"),
            expires=5_000.0,
        )

        listed = await ProposalStore(redis).pending(str(OWNER))

        assert [proposal.name for proposal in listed] == ["midi", "midi-pile", "matin"]

    async def test_one_skill_waiting_in_two_discussions_is_listed_twice(
        self, redis: IndexedRedis
    ) -> None:
        """The save keeps one version per discussion; nothing here hides the other's."""
        _kept(
            redis,
            _proposal(OWNER, "notes", "a" * 32, created_at="2026-12-24T09:00:00+00:00"),
        )
        _kept(
            redis,
            _proposal(
                OWNER,
                "notes",
                "b" * 32,
                created_at="2026-12-24T11:00:00+00:00",
                runtime_id="44444444-4444-4444-4444-444444444444",
            ),
        )

        listed = await ProposalStore(redis).pending(str(OWNER))

        assert [(proposal.id, proposal.name) for proposal in listed] == [
            ("b" * 32, "notes"),
            ("a" * 32, "notes"),
        ]

    async def test_an_index_member_whose_record_expired_is_ignored(
        self, redis: IndexedRedis
    ) -> None:
        """The index is pruned at the next save only: its member outlives the record."""
        _kept(redis, _proposal(OWNER, "encore-la", "a" * 32))
        _kept(redis, _proposal(OWNER, "expiree", "b" * 32))
        del redis.records[proposal_key(str(OWNER), "b" * 32)]

        listed = await ProposalStore(redis).pending(str(OWNER))

        assert [proposal.name for proposal in listed] == ["encore-la"]

    async def test_a_record_that_is_not_that_proposal_is_ignored(self, redis: IndexedRedis) -> None:
        """Unreadable, or filed under an id or an account it does not carry."""
        _kept(redis, _proposal(OWNER, "lisible", "a" * 32))
        redis.indexes[index_key(str(OWNER))]["b" * 32] = 1_000.0
        redis.records[proposal_key(str(OWNER), "b" * 32)] = "{not json"
        redis.indexes[index_key(str(OWNER))]["c" * 32] = 1_000.0
        redis.records[proposal_key(str(OWNER), "c" * 32)] = _proposal(
            OWNER, "autre-id", "f" * 32
        ).to_json()
        redis.indexes[index_key(str(OWNER))]["d" * 32] = 1_000.0
        redis.records[proposal_key(str(OWNER), "d" * 32)] = _proposal(
            OTHER, "autre-compte", "d" * 32
        ).to_json()

        listed = await ProposalStore(redis).pending(str(OWNER))

        assert [proposal.name for proposal in listed] == ["lisible"]

    async def test_an_account_with_nothing_kept_has_nothing_pending(
        self, redis: IndexedRedis
    ) -> None:
        assert await ProposalStore(redis).pending(str(OWNER)) == []


class TestService:
    async def test_the_accounts_pending_proposals_are_read_by_its_id(
        self, redis: IndexedRedis
    ) -> None:
        _kept(redis, _proposal(OWNER, "notes", "a" * 32))
        _kept(redis, _proposal(OTHER, "ailleurs", "b" * 32))

        listed = await proposal_service.pending(OWNER, redis=redis)

        assert [proposal.name for proposal in listed] == ["notes"]

    async def test_an_unreadable_cache_is_said_not_read_as_none(self, redis: IndexedRedis) -> None:
        """« Nothing is waiting » and « the cache did not answer » are two answers."""
        _kept(redis, _proposal(OWNER, "notes", "a" * 32))
        redis.fail = True

        with pytest.raises(ProposalRefusal) as refusal:
            await proposal_service.pending(OWNER, redis=redis)

        assert refusal.value.code == UNAVAILABLE
