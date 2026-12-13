"""A refusal judges one answer, under one rule: it never retires an article for good.

Production, 2026-12-13: every refused title translation stayed refused, whatever refused it —
a rule corrected since, a change of language, an answer a second call would have gotten right —
and the page counted them « awaiting translation » for good.
"""

from datetime import UTC, datetime, timedelta

import pytest

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_RULES_VERSION
from src.domains.news.translation.retry_policy import (
    RefusalVerdict,
    attempts_max,
    refusal_verdict,
)

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
CURRENT = NEWS_TRANSLATION_RULES_VERSION


def test_each_wait_buys_one_more_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    """The number of attempts follows the configured waits: none configured, one attempt."""
    assert attempts_max() == len(settings.news_translation_retry_waits_seconds) + 1
    monkeypatch.setattr(settings, "news_translation_retry_waits_seconds", [])
    verdict = refusal_verdict(
        uncertain=False, attempted=True, rejected=True, attempts=0, rules_version=None, now=NOW
    )
    assert verdict == RefusalVerdict(attempts=1, retry_at=None, rules_version=CURRENT)


def test_an_unknown_outcome_is_never_offered_again_automatically() -> None:
    """A generation whose outcome is unknown is never relaunched (ADR-221): only the person."""
    verdict = refusal_verdict(
        uncertain=True, attempted=True, rejected=False, attempts=1, rules_version=CURRENT, now=NOW
    )
    # No rules version either: a later change of rules must not offer it again.
    assert verdict == RefusalVerdict(attempts=1, retry_at=None, rules_version=None)


def test_a_refusal_before_any_call_left_is_offered_again_at_once() -> None:
    """A change of language, a moved revision, a budget spent: no call left, nothing to wait for."""
    verdict = refusal_verdict(
        uncertain=False, attempted=False, rejected=False, attempts=1, rules_version=CURRENT, now=NOW
    )
    assert verdict == RefusalVerdict(attempts=1, retry_at=NOW, rules_version=CURRENT)


def test_a_call_that_ended_without_words_waits_longer_each_time_then_for_the_person() -> None:
    """Billed or not: a provider refusing the words, or a slot that cannot run, would refuse
    them again at once."""
    attempts, version = 0, None
    waits = []
    for _ in range(attempts_max()):
        verdict = refusal_verdict(
            uncertain=False,
            attempted=True,
            rejected=True,
            attempts=attempts,
            rules_version=version,
            now=NOW,
        )
        attempts, version = verdict.attempts, verdict.rules_version
        waits.append(verdict.retry_at)
        assert version == CURRENT
    assert waits[:-1] == [
        NOW + timedelta(seconds=delay) for delay in settings.news_translation_retry_waits_seconds
    ]
    assert waits[-1] is None
    assert attempts == attempts_max()


def test_attempts_judged_under_older_rules_do_not_count() -> None:
    """A rule changed since: the attempts it refused are no evidence against the article."""
    verdict = refusal_verdict(
        uncertain=False,
        attempted=True,
        rejected=True,
        attempts=attempts_max(),
        rules_version=CURRENT - 1,
        now=NOW,
    )
    assert verdict.attempts == 1
    first_wait = settings.news_translation_retry_waits_seconds[0]
    assert verdict.retry_at == NOW + timedelta(seconds=first_wait)


def test_a_call_withdrawn_unjudged_counts_but_is_offered_again_at_once() -> None:
    """Cancelled or stale after its call left: counted, yet judged by no rule."""
    verdict = refusal_verdict(
        uncertain=False, attempted=True, rejected=False, attempts=0, rules_version=None, now=NOW
    )
    assert verdict == RefusalVerdict(attempts=1, retry_at=NOW, rules_version=CURRENT)
