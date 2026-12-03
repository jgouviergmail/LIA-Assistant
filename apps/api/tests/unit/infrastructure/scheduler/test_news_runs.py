"""A News claim ends its own way: a register that cannot be written costs no other account.

``serve_news_claim`` files the claim's decision when the claim ends, whatever it ended on.
That filing opens its own transaction and can fail; ``recover_news_decisions`` files it again
on a later pass. Its failure must therefore never escape the claim: gathered with the other
accounts' claims, it would end the pass while they still run, and raised during a
cancellation it would replace the cancellation itself.
"""

import asyncio
from uuid import UUID, uuid4

import pytest

from src.domains.news.job_state import NewsJobClaim
from src.infrastructure.scheduler import news_runs

pytestmark = pytest.mark.unit


def _claim() -> NewsJobClaim:
    return NewsJobClaim(job_id=uuid4(), user_id=uuid4(), token=uuid4(), fence=1)


async def _published(_owner: UUID, _job: UUID) -> bool:
    return True


async def _register_down(_job: UUID) -> None:
    raise ConnectionError("register unavailable")


async def test_a_decision_the_register_could_not_file_ends_no_other_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served: list[UUID] = []

    async def unit(claim: NewsJobClaim, **_: object) -> bool:
        served.append(claim.job_id)
        return True

    monkeypatch.setattr(news_runs, "run_news_unit", unit)
    monkeypatch.setattr(news_runs, "publish_translation", _published)
    monkeypatch.setattr(news_runs, "file_news_decision", _register_down)
    claims = (_claim(), _claim())

    await asyncio.gather(*(news_runs.serve_news_claim(claim) for claim in claims))

    assert served == [claim.job_id for claim in claims]


async def test_a_cancelled_claim_stays_cancelled_when_its_decision_cannot_be_filed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def cancelled(_claim: NewsJobClaim, **_: object) -> bool:
        raise asyncio.CancelledError

    monkeypatch.setattr(news_runs, "run_news_unit", cancelled)
    monkeypatch.setattr(news_runs, "publish_translation", _published)
    monkeypatch.setattr(news_runs, "file_news_decision", _register_down)

    with pytest.raises(asyncio.CancelledError):
        await news_runs.serve_news_claim(_claim())
