"""A committed change invalidates passive snapshots before announcing a fresh read."""

from uuid import UUID, uuid4

import pytest

from src.domains.news import events
from src.infrastructure.startup import registries

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("cache_fails", [False, True])
async def test_cache_settles_before_hint_and_failure_cannot_suppress_hint(
    monkeypatch: pytest.MonkeyPatch,
    cache_fails: bool,
) -> None:
    seen: list[tuple[str, UUID]] = []
    owner = uuid4()

    async def invalidate(account: UUID) -> None:
        seen.append(("invalidate", account))
        if cache_fails:
            raise ConnectionError("disposable cache unavailable")

    async def publish(account: UUID, payload: dict[str, object]) -> bool:
        seen.append(("publish", account))
        assert payload["user_id"] == str(owner)
        assert set(payload) == {"type", "user_id", "signal_id", "observed_at"}
        return True

    monkeypatch.setattr(events, "_invalidator", invalidate, raising=False)
    monkeypatch.setattr(events, "publish_to_user", publish)
    await events._publish(owner)
    assert seen == [("invalidate", owner), ("publish", owner)]


def test_missing_adapter_is_explicit_and_startup_installs_the_native_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(events, "_invalidator", None, raising=False)
    with pytest.raises(RuntimeError, match="news_invalidator_not_installed"):
        events.news_invalidator()
    registries.init_news_invalidation()
    assert callable(events.news_invalidator())
