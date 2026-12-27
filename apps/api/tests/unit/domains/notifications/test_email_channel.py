"""The fourth notification channel: an e-mail from LIA's own mailbox (spec 2026-12-23).

It is the one channel that is OFF until the person switches it on, and it exists only
while the account has an active mailbox for LIA: a stored « on » with no mailbox is off at
the policy door, the grid says whether the column is offered, and switching it on without
a mailbox is refused. Switching it off is always allowed.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from src.core.constants import NOTIFICATION_CHANNEL_DEFAULTS
from src.core.exceptions import ValidationError
from src.domains.notifications import channel_policy, preference_service
from src.domains.notifications.channel_policy import channels_for
from src.domains.notifications.preference_service import NotificationPreferenceService
from src.domains.notifications.preferences import ChannelChoice, choice_from
from src.domains.notifications.preferences_schemas import NotificationChannelUpdate
from src.domains.shared.notification_events import (
    NotificationChannel,
    NotificationEvent,
    assert_notification_registry_completeness,
)
from src.infrastructure.proactive.channel_decisions import NotificationChannels

pytestmark = pytest.mark.unit

OWNER = uuid4()


class _Overrides:
    """The stored overrides of one account, and what was switched."""

    def __init__(self, stored: dict[str, dict[str, bool]] | None = None) -> None:
        self.stored = stored or {}

    async def overrides_for(self, user_id: UUID) -> dict[str, dict[str, bool]]:
        return self.stored

    async def set_channel(
        self, user_id: UUID, event: NotificationEvent, channel: NotificationChannel, enabled: bool
    ) -> dict[str, dict[str, bool]]:
        self.stored = {
            **self.stored,
            event.value: {**self.stored.get(event.value, {}), channel.value: enabled},
        }
        return self.stored


class _Mailbox:
    """Whether the account has an active mailbox for LIA, and how often it was asked."""

    def __init__(self, available: bool) -> None:
        self.available = available
        self.asked = 0

    async def __call__(self, db: object, user_id: UUID) -> bool:
        assert user_id == OWNER
        self.asked += 1
        return self.available


def _policy(
    monkeypatch: pytest.MonkeyPatch, stored: dict[str, dict[str, bool]] | None, available: bool
) -> _Mailbox:
    mailbox = _Mailbox(available)
    overrides = _Overrides(stored)
    monkeypatch.setattr(channel_policy, "NotificationPreferenceRepository", lambda db: overrides)
    monkeypatch.setattr(channel_policy, "email_channel_available", mailbox)
    return mailbox


# --- the default -----------------------------------------------------------------------------


def test_every_channel_states_whether_it_is_on_until_switched() -> None:
    assert set(NOTIFICATION_CHANNEL_DEFAULTS) == {channel.value for channel in NotificationChannel}
    assert_notification_registry_completeness()


def test_nothing_stored_means_the_app_s_channels_on_and_the_email_off() -> None:
    choice = choice_from(None, NotificationEvent.REMINDER)

    assert (choice.push, choice.toast, choice.banner, choice.email) == (True, True, True, False)


def test_the_email_is_on_only_where_the_person_switched_it_on() -> None:
    stored = {"reminder": {"email": True}}

    assert choice_from(stored, NotificationEvent.REMINDER).email is True
    assert choice_from(stored, NotificationEvent.ROUTINE).email is False
    # Its neighbours keep their own defaults.
    assert choice_from(stored, NotificationEvent.REMINDER).push is True


# --- the policy door -------------------------------------------------------------------------


async def test_an_email_switched_on_leaves_while_the_mailbox_is_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _policy(monkeypatch, {"reminder": {"email": True}}, available=True)

    assert (await channels_for(object(), OWNER, NotificationEvent.REMINDER)).email is True


async def test_an_email_switched_on_is_off_once_the_mailbox_is_not_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _policy(monkeypatch, {"reminder": {"email": True}}, available=False)

    choice = await channels_for(object(), OWNER, NotificationEvent.REMINDER)

    # The stored switch is kept; the notification takes its other channels as chosen.
    assert (choice.email, choice.push, choice.toast) == (False, True, True)


async def test_the_mailbox_is_asked_only_for_an_event_whose_email_is_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mailbox = _policy(monkeypatch, {"reminder": {"email": True}}, available=True)

    await channels_for(object(), OWNER, NotificationEvent.ROUTINE)
    assert mailbox.asked == 0
    await channels_for(object(), OWNER, NotificationEvent.REMINDER)
    assert mailbox.asked == 1


async def test_a_notification_outside_the_grid_never_leaves_by_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mailbox = _policy(monkeypatch, {"reminder": {"email": True}}, available=True)

    assert (await channels_for(object(), OWNER, None)).email is False
    assert mailbox.asked == 0


def test_a_chain_reads_whether_the_email_may_leave() -> None:
    on = NotificationChannels(
        NotificationEvent.REMINDER, ChannelChoice(push=True, toast=True, banner=True, email=True)
    )
    off = NotificationChannels(
        NotificationEvent.REMINDER, ChannelChoice(push=True, toast=True, banner=True)
    )
    # A notification outside the grid is nobody's switch: whatever its choice says.
    outside = NotificationChannels(
        None, ChannelChoice(push=True, toast=True, banner=True, email=True)
    )

    assert on.email_allowed and not off.email_allowed and not outside.email_allowed


def test_an_email_nobody_switched_on_is_never_counted_as_a_channel_withheld() -> None:
    """The counter says what people switched OFF: the e-mail starts off, and counted so it
    would drown every other channel at each notification of every account."""
    from prometheus_client import REGISTRY

    from src.infrastructure.proactive.channel_decisions import _count_withheld

    def withheld(channel: str) -> float:
        labels = {"event": "reminder", "channel": channel}
        return REGISTRY.get_sample_value("notification_channel_withheld_total", labels) or 0.0

    before = {channel: withheld(channel) for channel in ("email", "push")}

    _count_withheld(NotificationEvent.REMINDER, ChannelChoice(push=False, toast=True, banner=True))

    assert withheld("email") == before["email"]
    assert withheld("push") == before["push"] + 1


# --- the grid, read and switched ---------------------------------------------------------------


def _service(
    monkeypatch: pytest.MonkeyPatch, stored: dict[str, dict[str, bool]] | None, available: bool
) -> tuple[NotificationPreferenceService, _Overrides]:
    overrides = _Overrides(stored)
    monkeypatch.setattr(
        preference_service, "NotificationPreferenceRepository", lambda db: overrides
    )
    monkeypatch.setattr(preference_service, "email_channel_available", _Mailbox(available))
    return NotificationPreferenceService(object()), overrides  # type: ignore[arg-type]


@pytest.mark.parametrize("available", [True, False])
async def test_the_grid_says_whether_the_email_is_offered_and_each_row_its_switch(
    monkeypatch: pytest.MonkeyPatch, available: bool
) -> None:
    service, _ = _service(monkeypatch, {"reminder": {"email": True}}, available)

    grid = await service.grid(OWNER, superuser=False)

    assert grid.email_available is available
    rows = {row.event: row.email for row in grid.events}
    # What the person stored, whatever the mailbox: the column, not the row, says it is offered.
    assert rows[NotificationEvent.REMINDER] is True and rows[NotificationEvent.ROUTINE] is False


async def test_switching_the_email_on_without_a_mailbox_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, overrides = _service(monkeypatch, None, available=False)
    on = NotificationChannelUpdate(
        event=NotificationEvent.REMINDER, channel=NotificationChannel.EMAIL, enabled=True
    )

    with pytest.raises(ValidationError):
        await service.switch(OWNER, on, superuser=False)

    assert overrides.stored == {}


async def test_switching_the_email_off_is_never_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    service, overrides = _service(monkeypatch, {"reminder": {"email": True}}, available=False)
    off = NotificationChannelUpdate(
        event=NotificationEvent.REMINDER, channel=NotificationChannel.EMAIL, enabled=False
    )

    row = await service.switch(OWNER, off, superuser=False)

    assert row.email is False and overrides.stored == {"reminder": {"email": False}}


async def test_switching_the_email_on_with_a_mailbox_is_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, overrides = _service(monkeypatch, None, available=True)
    on = NotificationChannelUpdate(
        event=NotificationEvent.REMINDER, channel=NotificationChannel.EMAIL, enabled=True
    )

    row = await service.switch(OWNER, on, superuser=False)

    assert row.email is True and overrides.stored == {"reminder": {"email": True}}
