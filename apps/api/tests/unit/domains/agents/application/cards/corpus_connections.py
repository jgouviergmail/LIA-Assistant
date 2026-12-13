"""The drafts of what connects to the account that no test records (ADR-410).

A signed-in device, the other devices, a connector's preference, a Live
provider's settings, the Live reflexes, a personalisation: each is a recorded
draft whose thing holds the values a case needs, set on every side that states
them — the intent restates the side the command acts on.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from tests.unit.domains.agents.application.cards.drafts import (
    recorded,
    settings_patch,
    with_values,
)

__all__ = [
    "SIGNED_IN",
    "built_connection_drafts",
    "connector_preference",
    "live_reflexes",
    "live_settings",
    "other_devices",
    "personalised",
    "signed_in_device",
]

#: When a device signed in and when it was last active, far enough ahead to stay ahead.
SIGNED_IN: Final = "2099-01-10T08:00:00Z"
LAST_ACTIVE: Final = "2099-01-15T09:03:00Z"
#: A device the security settings know nothing of, as a session row holds it.
_BARE_SESSION: Final[Mapping[str, object]] = {
    "auth_methods": [],
    "created_at": SIGNED_IN,
    "current": False,
    "device_name": None,
    "id": "0123456789abcdef",
    "ip_trunc": None,
    "last_seen_at": None,
    "os_family": None,
    "ua_family": None,
}


def signed_in_device(*, current: bool) -> dict[str, object]:
    """A named laptop to sign out, its address and its last activity known."""
    named = recorded("device_session.revoke", {"before.session_to_revoke.device_name": "My laptop"})
    values = {
        "current": current,
        "created_at": SIGNED_IN,
        "last_seen_at": LAST_ACTIVE,
        "ip_trunc": "192.168.1.x",
    }
    return with_values(named, "session_to_revoke", values, sides=("before", "intent"))


def other_devices(*sessions: Mapping[str, object]) -> dict[str, object]:
    """The other signed-in devices, each a session row with the fields given set."""
    rows = [{**_BARE_SESSION, "id": f"{index:016x}", **row} for index, row in enumerate(sessions)]
    return with_values(
        recorded("device_sessions.revoke_others"),
        "other_sessions_to_revoke",
        {"sessions": rows},
        sides=("before", "intent"),
    )


def connector_preference(
    connector_type: str, name: str, was: str | None, now: str | None
) -> dict[str, object]:
    """One preference of a connector set, changed or cleared, on an account with an address."""
    content = recorded("connector_preferences.update")
    held = {"connector_type": connector_type, "account_email": "reader@example.test"}
    before = with_values(
        content, "connector_preferences", {**held, "preferences": {name: was}}, sides=("before",)
    )
    return with_values(
        before,
        "connector_preferences",
        {**held, "preferences": {name: now}},
        sides=("after", "intent"),
    )


def live_settings(was: Mapping[str, object], now: Mapping[str, object]) -> dict[str, object]:
    """A Live provider's settings: ``was`` over the recorded ones before, ``now`` after."""
    content = recorded("live_connector_preferences.update")
    stored = content["before"]
    assert isinstance(stored, dict)
    settings = stored["live_connector_settings"]["settings"]
    before = with_values(
        content, "live_connector_settings", {"settings": {**settings, **was}}, sides=("before",)
    )
    return with_values(
        before,
        "live_connector_settings",
        {"settings": {**settings, **now}},
        sides=("after", "intent"),
    )


def live_reflexes(was: Mapping[str, object], now: Mapping[str, object]) -> dict[str, object]:
    """The Live reflexes: ``was`` over the recorded values before, ``now`` after."""
    content = recorded("live_preferences.update")
    stored = content["before"]
    assert isinstance(stored, dict)
    values = stored["live_reflexes"]["values"]
    before = with_values(content, "live_reflexes", {"values": {**values, **was}}, sides=("before",))
    return with_values(
        before, "live_reflexes", {"values": {**values, **now}}, sides=("after", "intent")
    )


def built_connection_drafts() -> dict[str, list[dict[str, object]]]:
    """Every draft of this family no test records: each field a card reads, each effect it states."""
    return {
        "device_session.revoke": [signed_in_device(current=True)],
        "device_sessions.revoke_others": [
            other_devices(
                {"device_name": "Tablette"}, {"ua_family": "firefox", "os_family": "linux"}
            )
        ],
        "connector_preferences.update": [
            connector_preference("google_tasks", "default_task_list_name", None, "Courses"),
            connector_preference("google_gmail", "signature", "— Ada", None),
        ],
        "live_connector_preferences.update": [
            live_settings(
                {"model": "model", "thinking_level": None, "idle_timeout_seconds": 60},
                {
                    "model": "model-2",
                    "thinking_level": "low",
                    "idle_timeout_seconds": 90,
                    "session_max_minutes": 0,
                    "session_budget_eur": 3.5,
                },
            )
        ],
        "live_preferences.update": [
            live_reflexes({"result_delivery": "interrupt"}, {"result_delivery": "when_idle"})
        ],
        "preferences.update": [personalised()],
    }


def personalised() -> dict[str, object]:
    """A personalisation that loosens the MCP strategy, with settings read a way of their own."""
    return settings_patch(
        "preferences.update",
        {
            "theme_light_start_minute": 420,
            "theme_dark_start_minute": 1320,
            "mcp_hitl_required": True,
            "image_generation_output_format": "png",
            "personality_id": None,
            "image_generation_default_quality": "medium",
        },
        {
            "theme_light_start_minute": 450,
            "theme_dark_start_minute": 1380,
            "mcp_hitl_required": False,
            "image_generation_output_format": "webp",
            "personality_id": "3f2e1d0c-9b8a-4765-8432-10fedcba9876",
            "image_generation_default_quality": "high",
        },
    )
