"""An interpretation is reused while what its meaning depends on is unchanged.

Before 2026-10-21 the checkpoint keyed on the policy REVISION, so editing the hours or
the daily limit had every fact interpreted, and paid for, again.
"""

from datetime import UTC, datetime

import pytest

from src.domains.proactive_discussions.context_store.checkpoints import (
    interpretation_signature,
    readiness_signature,
)
from src.domains.proactive_discussions.schemas import DiscussionPolicy
from src.domains.shared.discussion_sources import SourceKey
from src.infrastructure.owner_identity import OwnerIdentity
from tests.helpers.owner_identity import FICTIONAL_OWNER

pytestmark = pytest.mark.unit

NOBODY = OwnerIdentity.empty()

BASE = DiscussionPolicy(
    enabled=True,
    start_hour=9,
    end_hour=20,
    timezone="Europe/Berlin",
    daily_max=2,
    sources=(SourceKey.CALENDAR, SourceKey.MEMORIES),
    sensitive_topics=("health",),
    forbidden_topics=("Fictional topic",),
    revision=3,
)


@pytest.mark.parametrize(
    "change",
    [
        {"start_hour": 7},
        {"end_hour": 22},
        {"daily_max": None},
        {"enabled": False},
        {"paused_until": datetime(2026, 10, 22, tzinfo=UTC)},
        {"revision": 4},
        # Order and spelling carry no meaning.
        {"sources": (SourceKey.MEMORIES, SourceKey.CALENDAR)},
        {"forbidden_topics": ("  fictional TOPIC ",)},
    ],
)
def test_when_lia_may_speak_never_changes_what_a_fact_means(change):
    changed = BASE.model_copy(update=change)
    assert interpretation_signature(changed, "fr-FR", identity=NOBODY) == interpretation_signature(
        BASE, "fr-FR", identity=NOBODY
    )


@pytest.mark.parametrize(
    "change",
    [
        {"sources": (SourceKey.CALENDAR,)},
        {"sensitive_topics": ()},
        {"forbidden_topics": ("Another fictional topic",)},
        {"timezone": "America/New_York"},
    ],
)
def test_what_a_fact_may_be_read_as_changes_the_signature(change):
    changed = BASE.model_copy(update=change)
    assert interpretation_signature(changed, "fr-FR", identity=NOBODY) != interpretation_signature(
        BASE, "fr-FR", identity=NOBODY
    )


def test_the_summaries_language_changes_the_signature():
    assert interpretation_signature(BASE, "fr-FR", identity=NOBODY) != interpretation_signature(
        BASE, "en-US", identity=NOBODY
    )


def test_readiness_follows_its_interpretation_the_epoch_and_the_directives():
    signature = interpretation_signature(BASE, "fr-FR", identity=NOBODY)
    ready = readiness_signature(signature, 2, "directives-a")
    assert ready == readiness_signature(signature, 2, "directives-a")
    assert ready != readiness_signature(signature, 3, "directives-a")
    assert ready != readiness_signature(signature, 2, "directives-b")
    other = interpretation_signature(
        BASE.model_copy(update={"timezone": "UTC"}), "fr-FR", identity=NOBODY
    )
    assert ready != readiness_signature(other, 2, "directives-a")


def test_who_the_person_is_changes_what_a_fact_means() -> None:
    """ADR-412: a mail from their own address is theirs; a fact read without knowing it is
    read again once, and once only."""
    told = interpretation_signature(BASE, "fr-FR", identity=FICTIONAL_OWNER)

    assert told != interpretation_signature(BASE, "fr-FR", identity=NOBODY)
    assert told == interpretation_signature(BASE, "fr-FR", identity=FICTIONAL_OWNER)
    moved = OwnerIdentity.build(
        full_name="Robin Fictional",
        login_email="robin@example.test",
        account_addresses=("robin.new@example.test",),
        phone_number="+33612345678",
        phone_verified=True,
    )
    assert told != interpretation_signature(BASE, "fr-FR", identity=moved)


def test_verifying_the_phone_changes_nothing_of_what_a_fact_means() -> None:
    unverified = OwnerIdentity.build(
        full_name="Robin Fictional",
        login_email="robin@example.test",
        account_addresses=("robin.work@example.test",),
        phone_number="+33612345678",
        phone_verified=False,
    )

    assert interpretation_signature(BASE, "fr-FR", identity=unverified) == (
        interpretation_signature(BASE, "fr-FR", identity=FICTIONAL_OWNER)
    )
