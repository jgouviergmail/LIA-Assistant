"""The notification grid's port: offered by its owner, refused when absent (ADR-406, F009).

The assistant's tools reach the grid through ``domains/shared/notification_grid`` because
``notifications`` imports ``agents``. Three facts hold that seam: a port nobody installed
is an error (never an empty grid), the boot installs the settings' own door and refuses
to start without it, and the assistant's projection of the grid keeps every field the
settings carry.
"""

from __future__ import annotations

import pytest

from src.domains.agents.application.notification_preference_schemas import (
    NotificationGridProjection,
)
from src.domains.notifications.assistant_grid import AssistantGridDoor
from src.domains.notifications.preferences_schemas import (
    EventChannelsView,
    NotificationPreferencesView,
)
from src.domains.shared import notification_grid as port
from src.domains.shared.notification_events import NotificationEvent, NotificationGroup
from src.infrastructure.startup import registries
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


@pytest.fixture
def empty_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """A process where nobody installed the door (restored after the test)."""
    monkeypatch.setattr(port._PORT, "door", None)


@pytest.mark.usefixtures("empty_port")
def test_a_port_nobody_installed_is_an_error_never_an_empty_grid() -> None:
    with pytest.raises(RuntimeError, match="not installed"):
        port.notification_grid()
    with pytest.raises(StartupCompletenessError, match="not installed"):
        port.assert_notification_grid_installed()


@pytest.mark.usefixtures("empty_port")
def test_the_boot_installs_the_settings_own_door() -> None:
    registries._install_notification_grid()

    assert isinstance(port.notification_grid(), AssistantGridDoor)
    port.assert_notification_grid_installed()


def test_the_projection_keeps_every_field_the_settings_carry() -> None:
    view = NotificationPreferencesView(
        events=[
            EventChannelsView(
                event=NotificationEvent.REMINDER,
                group=NotificationGroup.SCHEDULED,
                push=False,
                toast=True,
                banner=True,
                email=True,
            ),
            EventChannelsView(
                event=NotificationEvent.SMS,
                group=NotificationGroup.MESSAGES,
                push=True,
                toast=False,
                banner=False,
                email=False,
            ),
        ],
        banner_enabled=False,
        email_available=True,
    )

    projection = NotificationGridProjection.of(view)

    assert projection.model_dump(mode="json") == view.model_dump(mode="json")
