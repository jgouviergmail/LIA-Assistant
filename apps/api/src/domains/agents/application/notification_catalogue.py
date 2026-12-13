"""Saved notification registrations and confirmed removal, separate from device permission;
the per-event channel grid, read and switched (ADR-406)."""

from src.domains.agents.application.notification_preference_schemas import (
    NotificationPreferencesPatch,
)
from src.domains.agents.application.notification_schemas import (
    NotificationDeviceRemoveRequest,
    NotificationDevicesRead,
)
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import RESULT_COLLECTION

NOTIFICATION_DEVICES_READ_MANIFEST = ToolManifest(
    name="get_lia_notification_devices_tool",
    agent="setting_agent",
    description="Read the current account's saved notification device registrations: id, name, device type, saved active state and timestamps. Follow next_cursor as after_id for all pages. These records do not grant browser/system permission or guarantee delivery. Push credentials never enter the result.",
    parameters=[
        ParameterSchema(
            name="query",
            type="object",
            required=False,
            description="Owned device selector or bounded page",
            schema=NotificationDevicesRead.model_json_schema(),
        )
    ],
    outputs=[
        OutputFieldSchema(
            path="devices", type="array", description="Saved notification registrations"
        ),
        OutputFieldSchema(path="total", type="integer", description="Matching registration count"),
        OutputFieldSchema(
            path="next_cursor", type="string", description="Next page, null when complete"
        ),
    ],
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="read",
    tool_category="readonly",
    binding_unit="lia_notification_devices",
    semantic_keywords=["my notification devices", "which devices receive notifications"],
    display=DisplayMetadata(emoji="🔔", i18n_key="get_lia_notification_devices", category="tool"),
)
NOTIFICATION_DEVICE_REMOVE_MANIFEST = ToolManifest(
    name="remove_lia_notification_device_tool",
    agent="setting_agent",
    description="Prepare exact human confirmation to remove one current owned notification-device registration selected by its saved id. No deletion before approval. Browser/system permission remains unchanged; register again on that device to restore notifications. Changed or rotated device registration requires a new preview.",
    parameters=[
        ParameterSchema(
            name="change",
            type="object",
            required=True,
            description="Owned saved device to remove",
            schema=NotificationDeviceRemoveRequest.model_json_schema(),
        )
    ],
    outputs=[
        OutputFieldSchema(path="draft", type="object", description="Pending exact confirmation")
    ],
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="draft",
    tool_category="delete",
    binding_unit="lia_notification_devices",
    semantic_keywords=[
        "remove a notification device",
        "stop server notifications on this saved device",
    ],
    display=DisplayMetadata(emoji="🔔", i18n_key="remove_lia_notification_device", category="tool"),
)

_GRID_UNIT = "lia_notification_preferences"

NOTIFICATION_PREFERENCES_READ_MANIFEST = ToolManifest(
    name="get_lia_notification_preferences_tool",
    agent="setting_agent",
    description="Read the current account's notification grid: for every event it receives (LIA's initiatives, interests, proactive discussions, reminders, routines, weather alerts, films on TV, received SMS, LIA connections, phone calls, workboard, meetings; incidents for an administrator), whether it is told by push (devices, ntfy, Telegram), by toast (a bubble in the open app) and by the banner under the header, and whether this instance offers the banner. Reading changes nothing and sends nothing.",
    parameters=[],
    outputs=[
        OutputFieldSchema(
            path="events",
            type="array",
            description="One row per event: push, toast, banner",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="banner_enabled",
            type="boolean",
            description="Whether the banner is offered",
            semantic_disposition=SemanticDisposition(
                "description", "Whether this instance offers the banner at all"
            ),
        ),
    ],
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="read",
    tool_category="readonly",
    binding_unit=_GRID_UNIT,
    semantic_keywords=[
        "how am I notified about reminders",
        "my notification settings by event",
    ],
    display=DisplayMetadata(
        emoji="🔔", i18n_key="get_lia_notification_preferences", category="tool"
    ),
)
NOTIFICATION_PREFERENCES_UPDATE_MANIFEST = ToolManifest(
    name="update_lia_notification_preferences_tool",
    agent="setting_agent",
    description="Switch how the person is told about events, directly: each change names an event, one channel — push (devices, ntfy, Telegram), toast (a bubble in the open app) or banner (the strip under the header, until read) — and on or off. Name only the switches asked, each event channel once; these reversible preferences need no confirmation. Switching a channel off never stops the event: LIA still writes the message and keeps it in the discussion. Read the grid first when an event's name is unsure.",
    parameters=[
        ParameterSchema(
            name="patch",
            type="object",
            required=True,
            description="The switches to change",
            schema=NotificationPreferencesPatch.model_json_schema(),
        )
    ],
    outputs=[
        OutputFieldSchema(
            path="application_result",
            type="object",
            description="What was saved",
            semantic_disposition=SemanticDisposition(
                "description", "The saved switches and how the change's commit ended"
            ),
        )
    ],
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    mutation_policy="draft",
    tool_category="update",
    binding_unit=_GRID_UNIT,
    initiative_eligible=False,
    semantic_keywords=[
        "stop push notifications for interests",
        "no banner for reminders",
        "turn the toasts back on",
    ],
    display=DisplayMetadata(
        emoji="🔔", i18n_key="update_lia_notification_preferences", category="tool"
    ),
)
