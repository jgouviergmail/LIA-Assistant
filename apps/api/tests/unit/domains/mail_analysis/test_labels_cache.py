"""The person's own labels, read at most once an hour per mailbox (2026-12-12).

A listing is not one call everywhere: Outlook walks its folders level by level and reads each
well-known folder (about ten Graph requests), Gmail lists its labels in one. The analysis reads
them for every run that sorts a mail, and they change rarely. What is pinned:

- **a hit costs no request**, a miss reads them live and keeps them with a TTL;
- **a Redis that cannot answer is a miss**, never a run without labels;
- **a listing that failed is never kept**: the next run reads it again;
- **an act of LIA's on the labels forgets them**, and a listing read before the act is never
  kept after it (the forgetting leaves a short mark, a listing is written only where none is);
- **the key names no mailbox in clear**: an account's address is digested.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.constants import (
    MAIL_ANALYSIS_LABELS_CACHE_SECONDS,
    MAIL_ANALYSIS_LABELS_FORGOTTEN_SECONDS,
)
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.labels import OwnLabel, OwnLabels
from src.domains.mail_analysis.labels_cache import (
    forget_labels,
    labels_cache_key,
    remembered_labels,
)
from src.domains.mail_analysis.source import MailSource

pytestmark = pytest.mark.unit

_MODULE = "src.domains.mail_analysis.labels_cache"
USER = uuid4()
OUTLOOK = MailSource(provider=ConnectorType.MICROSOFT_OUTLOOK, binding="camille@courriel.example")
THEIRS = OwnLabels(kind="folder", entries=(OwnLabel(ref="Factures/2026", name="Factures/2026"),))


class _FakeRedis:
    def __init__(self, *, broken: bool = False) -> None:
        self.store: dict[str, str] = {}
        self.broken = broken
        self.ttl: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        if self.broken:
            raise ConnectionError("redis is down")
        return self.store.get(key)

    async def set(
        self, key: str, value: str, ex: int | None = None, nx: bool = False
    ) -> bool | None:
        if self.broken:
            raise ConnectionError("redis is down")
        assert ex, "nothing is kept without a TTL"
        if nx and key in self.store:
            return None
        self.store[key] = value
        self.ttl[key] = ex
        return True


async def _remembered(redis: _FakeRedis, read: Any) -> OwnLabels:
    with patch(f"{_MODULE}.get_redis_cache", new=AsyncMock(return_value=redis)):
        return await remembered_labels(USER, OUTLOOK, read)


class TestReadAtMostOnceAnHour:
    async def test_a_miss_reads_them_live_and_keeps_them(self) -> None:
        redis = _FakeRedis()
        read = AsyncMock(return_value=THEIRS)

        assert await _remembered(redis, read) == THEIRS
        read.assert_awaited_once()
        assert redis.ttl == {labels_cache_key(USER, OUTLOOK): MAIL_ANALYSIS_LABELS_CACHE_SECONDS}

    async def test_a_hit_costs_no_request(self) -> None:
        redis = _FakeRedis()
        await _remembered(redis, AsyncMock(return_value=THEIRS))
        again = AsyncMock(return_value=OwnLabels(kind="folder", entries=()))

        assert await _remembered(redis, again) == THEIRS
        again.assert_not_awaited()

    async def test_none_made_is_an_answer_kept_too(self) -> None:
        redis = _FakeRedis()
        none = OwnLabels(kind="label", entries=())
        await _remembered(redis, AsyncMock(return_value=none))
        again = AsyncMock(return_value=THEIRS)

        assert await _remembered(redis, again) == none
        again.assert_not_awaited()


class TestNeverWorseThanNoCache:
    async def test_a_redis_that_cannot_answer_reads_them_live(self) -> None:
        read = AsyncMock(return_value=THEIRS)

        assert await _remembered(_FakeRedis(broken=True), read) == THEIRS
        read.assert_awaited_once()

    async def test_a_value_that_is_no_listing_of_ours_is_read_again(self) -> None:
        redis = _FakeRedis()
        redis.store[labels_cache_key(USER, OUTLOOK)] = "not a listing"
        read = AsyncMock(return_value=THEIRS)

        assert await _remembered(redis, read) == THEIRS
        read.assert_awaited_once()

    async def test_a_listing_that_failed_is_never_kept(self) -> None:
        redis = _FakeRedis()

        with pytest.raises(RuntimeError):
            await _remembered(redis, AsyncMock(side_effect=RuntimeError("graph down")))

        assert redis.store == {}


class TestTheKey:
    def test_it_names_the_account_and_never_the_mailbox_in_clear(self) -> None:
        key = labels_cache_key(USER, OUTLOOK)

        assert key.startswith("mail_analysis:labels:") and str(USER) in key
        assert "camille" not in key and "@" not in key

    def test_two_mailboxes_of_one_account_are_kept_apart(self) -> None:
        gmail = MailSource(provider=ConnectorType.GOOGLE_GMAIL, binding="camille@gmail.example")

        assert labels_cache_key(USER, OUTLOOK) != labels_cache_key(USER, gmail)


class TestForgotten:
    """An act of LIA's on the person's labels forgets the listing kept of that mailbox."""

    async def test_the_next_run_reads_them_again(self) -> None:
        redis = _FakeRedis()
        await _remembered(redis, AsyncMock(return_value=THEIRS))

        with patch(f"{_MODULE}.get_redis_cache", new=AsyncMock(return_value=redis)):
            await forget_labels(USER, OUTLOOK)
        again = AsyncMock(return_value=THEIRS)

        assert await _remembered(redis, again) == THEIRS
        again.assert_awaited_once()

    async def test_a_listing_read_before_the_change_is_never_kept_after_it(self) -> None:
        redis = _FakeRedis()

        async def read_while_changed() -> OwnLabels:
            # The person deletes a label through LIA while this run reads the old listing.
            with patch(f"{_MODULE}.get_redis_cache", new=AsyncMock(return_value=redis)):
                await forget_labels(USER, OUTLOOK)
            return THEIRS

        assert await _remembered(redis, read_while_changed) == THEIRS
        fresh = OwnLabels(kind="folder", entries=())
        again = AsyncMock(return_value=fresh)

        assert await _remembered(redis, again) == fresh
        again.assert_awaited_once()
        assert redis.ttl[labels_cache_key(USER, OUTLOOK)] == MAIL_ANALYSIS_LABELS_FORGOTTEN_SECONDS

    async def test_a_redis_that_cannot_answer_never_fails_the_act(self) -> None:
        broken = AsyncMock(return_value=_FakeRedis(broken=True))
        with patch(f"{_MODULE}.get_redis_cache", new=broken):
            await forget_labels(USER, OUTLOOK)


class TestTheCut:
    async def test_how_many_were_left_out_is_kept_with_the_listing(self) -> None:
        redis = _FakeRedis()
        cut = OwnLabels(kind="label", entries=THEIRS.entries, left_out=12)
        await _remembered(redis, AsyncMock(return_value=cut))

        assert await _remembered(redis, AsyncMock(return_value=THEIRS)) == cut
