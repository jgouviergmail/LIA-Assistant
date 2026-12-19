"""
Pydantic schemas for notifications domain.

Defines request/response models for FCM token management
and admin broadcast messaging.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from src.domains.notifications.models import BroadcastAudience


class TokenRegisterRequest(BaseModel):
    """Request to register a new FCM token."""

    token: str = Field(
        ...,
        min_length=10,
        description="Firebase Cloud Messaging token from the client",
    )
    device_type: str = Field(
        ...,
        pattern="^(android|ios|web)$",
        description="Device type: 'android', 'ios', or 'web'",
    )
    device_name: str | None = Field(
        None,
        max_length=100,
        description="Human-readable device name",
    )


class TokenRegisterResponse(BaseModel):
    """Response after registering an FCM token."""

    id: UUID
    device_type: str
    device_name: str | None
    created_at: datetime
    message: str = "Token registered successfully"


class TokenUnregisterRequest(BaseModel):
    """Request to unregister an FCM token."""

    token: str = Field(
        ...,
        min_length=10,
        description="FCM token to unregister",
    )


class TokenUnregisterResponse(BaseModel):
    """Response after unregistering an FCM token."""

    success: bool
    message: str


class UserTokensResponse(BaseModel):
    """Response listing user's registered tokens."""

    tokens: list[TokenInfo]
    total: int


class TokenInfo(BaseModel):
    """Information about a registered token."""

    id: UUID
    device_type: str
    device_name: str | None
    is_active: bool
    last_used_at: datetime | None
    created_at: datetime


# =============================================================================
# Admin Broadcast Schemas
# =============================================================================


class BroadcastMessageRequest(BaseModel):
    """Request to send a broadcast message to users."""

    message: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="The broadcast message content",
    )
    expires_in_days: int | None = Field(
        None,
        ge=1,
        le=365,
        description="Days until the broadcast expires (null = never)",
    )
    user_ids: list[UUID] | None = Field(
        None,
        min_length=1,
        description=(
            "Accounts to send to. Null sends to all active users; an empty list is "
            "refused — a cleared selection must never become « everyone » (ADR-312)."
        ),
    )


class BroadcastMessageResponse(BaseModel):
    """Response after sending a broadcast message."""

    success: bool
    broadcast_id: UUID
    total_users: int
    fcm_sent: int
    fcm_failed: int


class BroadcastInfo(BaseModel):
    """Information about a broadcast message."""

    id: UUID
    message: str
    sent_at: datetime
    sender_name: str | None = None


class UnreadBroadcastsResponse(BaseModel):
    """Response listing unread broadcasts for a user."""

    broadcasts: list[BroadcastInfo]
    total: int


class BroadcastRecipientView(BaseModel):
    """One named recipient of a targeted broadcast, as the admin history shows it."""

    id: UUID = Field(..., description="The recipient account.")
    full_name: str | None = Field(None, description="Profile name, when the account has one.")
    email: str = Field(..., description="Account e-mail (the admin surface shows it).")


class BroadcastHistoryItem(BaseModel):
    """One sent broadcast in the admin history (ADR-312)."""

    id: UUID = Field(..., description="Broadcast id.")
    message: str = Field(..., description="The message as the admin wrote it (never translated).")
    sent_at: datetime = Field(..., description="When it was sent (UTC).")
    sender_name: str | None = Field(None, description="The sending admin, when still known.")
    audience: BroadcastAudience = Field(..., description="all | selected.")
    recipients: list[BroadcastRecipientView] = Field(
        default_factory=list,
        description="The first recipients of a selected broadcast, in name order.",
    )
    recipients_total: int = Field(
        ..., ge=0, description="Exact number of recipient accounts that still exist."
    )
    reached_count: int = Field(
        ...,
        ge=0,
        description=(
            "Accounts the send reached at send time (a delivery figure; the addressed "
            "selection is `recipients` + `recipients_total`)."
        ),
    )
    expires_at: datetime | None = Field(None, description="Expiry instant; null = never.")
    expires_in_days: int | None = Field(
        None, ge=0, description="The expiry delay chosen at send time, in days; null = never."
    )
    is_expired: bool = Field(..., description="Whether the expiry instant has passed.")
    fcm_sent: int = Field(..., ge=0, description="Push notifications delivered at send time.")
    fcm_failed: int = Field(..., ge=0, description="Push notifications that failed at send time.")
    read_count: int = Field(..., ge=0, description="Accounts that dismissed it (exact count).")


class BroadcastHistoryResponse(BaseModel):
    """A page of the sent-broadcasts history with its exact total (ADR-312)."""

    items: list[BroadcastHistoryItem] = Field(..., description="The page, newest first.")
    total: int = Field(..., ge=0, description="Every broadcast ever sent (exact).")


# Rebuild models for forward references
UserTokensResponse.model_rebuild()


class HubTodayCounts(BaseModel):
    """How many rows of each hub section are dated on the person's calendar day.

    Read from the same statement as the section's total, over the instant each row
    shows, the day cut at the person's midnights (owner request 2026-12-18). Null
    when the section's source could not be read: never « nothing today ».
    """

    ends_at: datetime | None = Field(
        default=None,
        description=(
            "The person's next midnight: past it these figures describe yesterday, so a "
            "page left open reads them again then."
        ),
    )

    peer_messages: int | None = Field(
        default=None, ge=0, description="Relayed messages delivered today, both directions."
    )
    proactive: int | None = Field(
        default=None, ge=0, description="Proactive notifications sent today."
    )
    interests: int | None = Field(
        default=None, ge=0, description="Interest notifications sent today."
    )
    reminders: int | None = Field(
        default=None, ge=0, description="Waiting reminders that ring today."
    )
    scheduled: int | None = Field(
        default=None, ge=0, description="Routines switched on whose next run is today."
    )
    offers: int | None = Field(default=None, ge=0, description="Open habit proposals opened today.")
    workboard: int | None = Field(
        default=None, ge=0, description="Tickets needing the reader that fall due today."
    )
    discussions: int | None = Field(
        default=None, ge=0, description="Discussion openings published today."
    )
    sms: int | None = Field(default=None, ge=0, description="SMS received today.")
    weather_alerts: int | None = Field(
        default=None, ge=0, description="Weather alert firings claimed today."
    )


class HubCountsResponse(BaseModel):
    """One exact total per section of the notifications hub.

    Resolved in a single pass so a folded section can be CHOSEN from rather
    than opened to find out whether it holds anything. Every field is a
    cardinality, hence ``ge=0``; a section whose read failed reports 0 rather
    than taking the hub down with it.
    """

    sms: int | None = Field(default=None, ge=0, description="Retained SMS, null when unavailable.")
    weather_alerts: int | None = Field(
        default=None, ge=0, description="Recorded weather alert firings, null when unavailable."
    )
    discussions: int | None = Field(
        default=0,
        ge=0,
        description="Proactive discussion openings still shown in the conversation (ADR-358).",
    )
    peer_messages: int | None = Field(
        ge=0, description="Relayed messages delivered, both directions."
    )
    proactive: int | None = Field(ge=0, description="Proactive notifications ever sent.")
    interests: int | None = Field(ge=0, description="Interest notifications ever sent.")
    reminders: int | None = Field(
        ge=0,
        description=(
            "Reminders still WAITING. Not a history: a reminder is deleted the "
            "instant it fires, so this counts the future."
        ),
    )
    scheduled: int | None = Field(ge=0, description="Scheduled routines the account owns.")
    offers: int | None = Field(
        ge=0,
        description=(
            "OPEN habit proposals (ADR-375). Like reminders, a " "to-decide set, never a history."
        ),
    )
    workboard: int | None = Field(
        ge=0,
        description=(
            "Tickets that NEED the reader (ADR-276): a run stopped and waiting "
            "for them, or something late on their board. A to-decide set, never "
            "a tally of the whole board."
        ),
    )
    today: HubTodayCounts = Field(
        default_factory=HubTodayCounts,
        description="How many rows of each section are dated on the person's day.",
    )


class AndroidPushConfig(BaseModel):
    """Firebase client options a native Android shell initialises with.

    Not secrets: every Android build ships these inside its APK. They are
    published so ONE app can talk to whichever Firebase project its server
    owns, instead of a google-services.json baked into the binary.
    """

    app_id: str = Field(..., description="mobilesdk_app_id of the Android app")
    api_key: str = Field(..., description="Web API key of the Firebase project")
    project_id: str = Field(..., description="Firebase project id")
    sender_id: str = Field(..., description="Cloud Messaging sender id")


class IosPushConfig(BaseModel):
    """Where an iOS shell registers, since it cannot register with this server.

    Only the Apple Developer team owning the published app may notify it, and a
    self-hosted deployment is not that team — so the shell registers with the
    relay this deployment has chosen to use.
    """

    relay_url: str = Field(..., description="Base URL of the wake relay")


class PushConfigResponse(BaseModel):
    """What this deployment can offer each native platform.

    ``None`` means "no push on this platform here" — which a shell shows to the
    user, rather than registering a token nothing will ever send to.
    """

    android: AndroidPushConfig | None = Field(
        default=None,
        description="Firebase options, or null when this deployment has none",
    )
    ios: IosPushConfig | None = Field(
        default=None,
        description="Relay to register with, or null when none is configured",
    )
