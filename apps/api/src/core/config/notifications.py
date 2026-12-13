"""
Notifications configuration settings.

Firebase Cloud Messaging (FCM) configuration for push notifications.
Proactive notifications (interests) configuration.
"""

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    FCM_MESSAGE_TTL_SECONDS_DEFAULT,
    FCM_MESSAGE_TTL_SECONDS_MAX,
    INTEREST_NOTIFY_END_HOUR_DEFAULT,
    INTEREST_NOTIFY_START_HOUR_DEFAULT,
    MOMENTS_ABSENCE_MIN_DAYS_DEFAULT,
    MOMENTS_ABSENCE_RETURN_WINDOW_HOURS_DEFAULT,
    MOMENTS_BUSY_GUARD_CACHE_SECONDS_DEFAULT,
    MOMENTS_BUSY_GUARD_WINDOW_HOURS_DEFAULT,
    MOMENTS_CLAIM_LEASE_MINUTES_DEFAULT,
    MOMENTS_DETECT_INTERVAL_MINUTES_DEFAULT,
    MOMENTS_DETECT_LOOKBACK_MINUTES_DEFAULT,
    MOMENTS_EVENT_CHAIN_GAP_MINUTES_DEFAULT,
    MOMENTS_EVENT_FOLLOWUP_DELAY_MINUTES_DEFAULT,
    MOMENTS_EVENT_FOLLOWUP_MIN_SCORE_DEFAULT,
    MOMENTS_EVENT_FOLLOWUP_WINDOW_MINUTES_DEFAULT,
    MOMENTS_EVENT_MIN_DURATION_MINUTES_DEFAULT,
    MOMENTS_INVITATION_LEAD_HOURS_DEFAULT,
    MOMENTS_INVITATION_MIN_NOTICE_MINUTES_DEFAULT,
    MOMENTS_RETENTION_DAYS_DEFAULT,
    MOMENTS_SWEEP_BATCH_SIZE_DEFAULT,
    MOMENTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
    NOTIFICATION_BANNER_ENABLED_DEFAULT,
    NOTIFICATION_NOTICES_MAX_PER_USER_DEFAULT,
    NOTIFICATION_NOTICES_MAX_PER_USER_MAX,
    NOTIFICATION_NOTICES_MAX_PER_USER_MIN,
    PROACTIVE_FEEDBACK_ENABLED_DEFAULT,
    PROACTIVE_INJECT_LOOKBACK_HOURS_DEFAULT,
    PROACTIVE_INJECT_MAX_MESSAGES_DEFAULT,
    PROACTIVE_NOTIFICATION_MAX_LENGTH_DEFAULT,
)


class NotificationSettings(BaseSettings):
    """
    Configuration for push notifications (Firebase Cloud Messaging).
    Includes proactive notification settings for interests.

    All settings can be overridden via environment variables.
    """

    # Firebase Configuration
    firebase_credentials_path: str = Field(
        default="config/firebase-service-account.json",
        description="Path to Firebase service account JSON file",
    )
    firebase_project_id: str = Field(
        default="",
        description="Firebase project ID",
    )

    # ------------------------------------------------------------------
    # Firebase CLIENT options, published to the native Android shell
    # ------------------------------------------------------------------
    # These are not secrets: every Android build ships them inside its APK.
    # They live here so one published app can talk to whichever Firebase
    # project its server owns, initialising Firebase at runtime instead of
    # baking a google-services.json into the binary. Unset means the Android
    # shell receives no notifications from this deployment.
    firebase_android_app_id: str | None = Field(
        default=None,
        description=(
            "mobilesdk_app_id of the Android app in this deployment's Firebase "
            "project (NOT the package name)."
        ),
    )
    firebase_api_key: str | None = Field(
        default=None,
        description=(
            "API key of the ANDROID client in this deployment's Firebase project "
            "(api_key.current_key in google-services.json). Often the same string "
            "as the web key, but not always: a web key restricted by HTTP referrer "
            "is rejected from a device, which reads as 'push does not work'."
        ),
    )
    firebase_sender_id: str | None = Field(
        default=None,
        description="Cloud Messaging sender id of this deployment's Firebase project.",
    )

    # FCM Settings
    fcm_enabled: bool = Field(
        default=True,
        description="Enable/disable FCM notifications globally",
    )
    fcm_message_ttl_seconds: int = Field(
        default=FCM_MESSAGE_TTL_SECONDS_DEFAULT,
        ge=0,
        le=FCM_MESSAGE_TTL_SECONDS_MAX,
        description=(
            "How long Firebase keeps a push for an offline device, in seconds (Android, "
            "web push, APNs through FCM); past it Firebase drops the push, and what LIA "
            "archived in the app stays. 0 delivers now or never; FCM's own maximum is four weeks."
        ),
    )

    # ========================================================================
    # Proactive Notifications (Interests)
    # ========================================================================
    proactive_feedback_enabled: bool = Field(
        default=PROACTIVE_FEEDBACK_ENABLED_DEFAULT,
        description="Enable feedback buttons (thumbs up/down/block) on proactive messages",
    )
    interest_notify_start_hour: int = Field(
        default=INTEREST_NOTIFY_START_HOUR_DEFAULT,
        ge=0,
        le=23,
        description="Start hour for proactive notifications (user's local time, 0-23)",
    )
    interest_notify_end_hour: int = Field(
        default=INTEREST_NOTIFY_END_HOUR_DEFAULT,
        ge=0,
        le=23,
        description="End hour for proactive notifications (user's local time, 0-23)",
    )
    # Note: interest_notification_interval_minutes is in AgentsSettings (agents.py)
    proactive_notification_max_length: int = Field(
        default=PROACTIVE_NOTIFICATION_MAX_LENGTH_DEFAULT,
        ge=50,
        le=500,
        description="Max length for push notification preview (characters)",
    )

    # ========================================================================
    # Per-event channels and the banner (ADR-406)
    # ========================================================================
    notification_banner_enabled: bool = Field(
        default=NOTIFICATION_BANNER_ENABLED_DEFAULT,
        description=(
            "The banner under the header listing the unread notifications. Off: no "
            "notice is queued and the grid offers no banner switch; the notices already "
            "queued stay, unserved (a switch removes the capability, never the record)."
        ),
    )
    notification_notices_max_per_user: int = Field(
        default=NOTIFICATION_NOTICES_MAX_PER_USER_DEFAULT,
        ge=NOTIFICATION_NOTICES_MAX_PER_USER_MIN,
        le=NOTIFICATION_NOTICES_MAX_PER_USER_MAX,
        description=(
            "Unread notices one account keeps in the banner; past it the oldest leave the "
            "banner (the chat and the « Alertes » hub keep every notification)."
        ),
    )

    # ========================================================================
    # Proactive Message Injection (LangGraph State)
    # ========================================================================
    proactive_inject_max_messages: int = Field(
        default=PROACTIVE_INJECT_MAX_MESSAGES_DEFAULT,
        ge=1,
        le=20,
        description="Max proactive messages to inject into LangGraph state per turn",
    )
    proactive_inject_lookback_hours: int = Field(
        default=PROACTIVE_INJECT_LOOKBACK_HOURS_DEFAULT,
        ge=1,
        le=168,
        description="Lookback window (hours) when no checkpoint exists (new conversation)",
    )

    # ========================================================================
    # Anticipated moments — LIA comes back at an INSTANT, not at a tick
    # ========================================================================
    moments_enabled: bool = Field(
        default=False,
        description=(
            "Deployment ceiling for anticipated moments (PlatformCapability.MOMENTS). "
            "Off by default: it adds a scheduler job and a way to be interrupted."
        ),
    )
    moments_sweep_interval_minutes: int = Field(
        default=MOMENTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
        ge=1,
        le=60,
        description="Interval between moment sweeps (minutes). Jittered (ADR-254).",
    )
    moments_sweep_batch_size: int = Field(
        default=MOMENTS_SWEEP_BATCH_SIZE_DEFAULT,
        ge=1,
        le=200,
        description="Accounts examined per moment sweep.",
    )
    moments_claim_lease_minutes: int = Field(
        default=MOMENTS_CLAIM_LEASE_MINUTES_DEFAULT,
        ge=2,
        le=240,
        description=(
            "How long a claimed moment may go unsettled before the sweep gives "
            "it back. Generous on purpose: a lease shorter than a real serve "
            "would hand the same moment to a second worker mid-sentence."
        ),
    )
    moments_retention_days: int = Field(
        default=MOMENTS_RETENTION_DAYS_DEFAULT,
        ge=1,
        le=365,
        description=(
            "Days a settled moment row is kept before purge. Not a register: the "
            "durable trace is agent_effects and heartbeat_notifications."
        ),
    )
    moments_detect_lookback_minutes: int = Field(
        default=MOMENTS_DETECT_LOOKBACK_MINUTES_DEFAULT,
        ge=30,
        le=1440,
        description=(
            "How far back the calendar detector reads. Must exceed the follow-up "
            "window, or an event would stop being visible before its moment is due."
        ),
    )
    moments_detect_interval_minutes: int = Field(
        default=MOMENTS_DETECT_INTERVAL_MINUTES_DEFAULT,
        ge=1,
        le=1440,
        description=(
            "How often, at most, an account's calendar is read to detect moments; sooner when "
            "an event it read ends. The sweep still serves at every pass. Not longer than the "
            "lookback, or an event that ended between two reads could go unseen."
        ),
    )
    moments_event_followup_delay_minutes: int = Field(
        default=MOMENTS_EVENT_FOLLOWUP_DELAY_MINUTES_DEFAULT,
        ge=1,
        le=180,
        description="Minutes after an event ends before its follow-up falls due.",
    )
    moments_event_followup_window_minutes: int = Field(
        default=MOMENTS_EVENT_FOLLOWUP_WINDOW_MINUTES_DEFAULT,
        ge=15,
        le=720,
        description="How long a follow-up stays worth serving once due.",
    )
    moments_event_min_duration_minutes: int = Field(
        default=MOMENTS_EVENT_MIN_DURATION_MINUTES_DEFAULT,
        ge=5,
        le=240,
        description="Shortest event that can earn a follow-up.",
    )
    moments_event_followup_min_score: int = Field(
        default=MOMENTS_EVENT_FOLLOWUP_MIN_SCORE_DEFAULT,
        ge=1,
        le=5,
        description="Importance points an event must reach to earn a follow-up.",
    )
    moments_event_chain_gap_minutes: int = Field(
        default=MOMENTS_EVENT_CHAIN_GAP_MINUTES_DEFAULT,
        ge=0,
        le=120,
        description=("Two events closer than this are one block: only the last earns a " "moment."),
    )
    moments_invitation_lead_hours: int = Field(
        default=MOMENTS_INVITATION_LEAD_HOURS_DEFAULT,
        ge=1,
        le=72,
        description=(
            "How long before an invitation the person has not answered starts LIA may "
            "raise it. Also how far ahead the detection pass reads the calendar."
        ),
    )
    moments_invitation_min_notice_minutes: int = Field(
        default=MOMENTS_INVITATION_MIN_NOTICE_MINUTES_DEFAULT,
        ge=0,
        le=240,
        description=(
            "An unanswered invitation starting sooner than this is no longer raised: "
            "the heartbeat's own calendar alert covers the last hour."
        ),
    )
    moments_absence_min_days: int = Field(
        default=MOMENTS_ABSENCE_MIN_DAYS_DEFAULT,
        ge=2,
        le=30,
        description=(
            "Calendar days a period on the calendar must cover to earn a welcome back "
            "the morning after it ends."
        ),
    )
    moments_absence_return_window_hours: int = Field(
        default=MOMENTS_ABSENCE_RETURN_WINDOW_HOURS_DEFAULT,
        ge=2,
        le=24,
        description=(
            "How long into the first day back the welcome stays worth saying, counted "
            "from local midnight; the active window still decides when it is said."
        ),
    )

    # Do not interrupt someone who is in a meeting. ON by default: this is a
    # reduction of noise in a capability that already exists, not a new one.
    moments_busy_guard_enabled: bool = Field(
        default=True,
        description=(
            "Skip a heartbeat tick while a meeting the person attends is in "
            "progress. A moment is never deferred by it."
        ),
    )
    moments_busy_guard_window_hours: int = Field(
        default=MOMENTS_BUSY_GUARD_WINDOW_HOURS_DEFAULT,
        ge=1,
        le=12,
        description="Hours read either side of now to find a meeting in progress.",
    )
    moments_busy_guard_cache_seconds: int = Field(
        default=MOMENTS_BUSY_GUARD_CACHE_SECONDS_DEFAULT,
        ge=60,
        le=3600,
        description="How long a busy verdict is trusted before the calendar is re-read.",
    )

    @model_validator(mode="after")
    def _detection_sees_every_end(self) -> NotificationSettings:
        """Refuse a detection interval longer than the lookback: an event could go unseen.

        A follow-up is filed by a read made after its event ended, among the events of the
        lookback. Two reads further apart than the lookback could both miss an event that
        ended between them; the instance refuses to start on it instead.

        Returns:
            The validated settings.

        Raises:
            ValueError: The interval exceeds the lookback.
        """
        if self.moments_detect_interval_minutes > self.moments_detect_lookback_minutes:
            raise ValueError(
                "MOMENTS_DETECT_INTERVAL_MINUTES "
                f"({self.moments_detect_interval_minutes}) must not exceed "
                f"MOMENTS_DETECT_LOOKBACK_MINUTES ({self.moments_detect_lookback_minutes}): "
                "an event that ended between two reads would go unseen."
            )
        return self

    @model_validator(mode="after")
    def _invitation_window_is_open(self) -> NotificationSettings:
        """Refuse a notice that reaches the lead: an empty window silences a kind.

        An unanswered invitation is raised from the lead before its start until the
        notice before it. A notice as long as the lead leaves that window empty, and
        ``invitation_pending`` would never fire with its switch on and every gate
        green; the instance refuses to start on it instead.

        Returns:
            The validated settings.

        Raises:
            ValueError: The notice is not shorter than the lead.
        """
        if self.moments_invitation_min_notice_minutes >= self.moments_invitation_lead_hours * 60:
            raise ValueError(
                "MOMENTS_INVITATION_MIN_NOTICE_MINUTES "
                f"({self.moments_invitation_min_notice_minutes}) must be shorter than "
                f"MOMENTS_INVITATION_LEAD_HOURS ({self.moments_invitation_lead_hours} h): "
                "an empty window never raises an unanswered invitation."
            )
        return self
