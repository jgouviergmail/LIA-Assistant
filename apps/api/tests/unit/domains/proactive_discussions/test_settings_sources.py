"""The sources the discussions' settings offer: every one this instance can read from.

Media and News are off by default: on an instance that does not mount them, a switch for
« Films and series to watch » or « Kept articles » would command nothing, for ever. The
person's stored consent is theirs: it is neither shown nor lost while the instance holds
nothing to read — the same rule as the voice's domains and the radio's sources (ADR-423).
"""

from __future__ import annotations

import pytest

from src.core.config import Settings, settings
from src.domains.proactive_discussions.registry import SOURCE_REGISTRY
from src.domains.proactive_discussions.schemas import DiscussionPolicy
from src.domains.proactive_discussions.settings_service import settings_response
from src.domains.shared.discussion_sources import SourceKey

pytestmark = pytest.mark.unit

KEPT = {SourceKey.WATCHLIST: "media_enabled", SourceKey.NEWS: "news_enabled"}


def _offered(policy: DiscussionPolicy | None = None) -> list[SourceKey]:
    answer = settings_response(policy or DiscussionPolicy(), producer_enabled=False)
    return [option.key for option in answer.sources]


@pytest.mark.parametrize(("source", "flag"), KEPT.items(), ids=lambda value: str(value))
def test_a_source_the_instance_does_not_mount_is_offered_no_switch(
    source: SourceKey, flag: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for each in KEPT.values():
        monkeypatch.setattr(settings, each, True)
    assert source in _offered()

    monkeypatch.setattr(settings, flag, False)

    offered = _offered()
    assert source not in offered
    # Every other source keeps its place, in the catalogue's order.
    assert offered == [key for key in SOURCE_REGISTRY if key is not source]


def test_a_consent_given_before_is_kept_while_its_source_is_not_mounted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "media_enabled", False)
    policy = DiscussionPolicy(sources=(SourceKey.CALENDAR, SourceKey.WATCHLIST))

    answer = settings_response(policy, producer_enabled=False)

    assert answer.policy.sources == (SourceKey.CALENDAR, SourceKey.WATCHLIST)
    assert SourceKey.WATCHLIST not in [option.key for option in answer.sources]


def test_every_declared_flag_is_a_setting_of_the_instance() -> None:
    """A renamed setting would read as « off » and hide its source everywhere."""
    declared = {definition.feature_flag for definition in SOURCE_REGISTRY.values()} - {None}

    assert declared == set(KEPT.values())
    assert declared <= set(Settings.model_fields)
