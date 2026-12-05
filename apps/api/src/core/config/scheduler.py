"""
Scheduler configuration module.

Contains settings for background scheduling (APScheduler) — currently focused
on the scheduled-actions executor lifecycle (per-action wall-clock timeout
and stale-recovery threshold).

Phase: v1.21 — Timeout centralization (Vague 2)
Created: 2026-05-15
Reference: docs/technical/TIMEOUT_REGISTRY.md
"""

from __future__ import annotations

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    REMINDER_PROCESSING_STALE_TIMEOUT_MINUTES_DEFAULT,
    REMINDER_SNOOZE_LONG_MINUTES_DEFAULT,
    REMINDER_SNOOZE_MORNING_HOUR_DEFAULT,
    REMINDER_SNOOZE_SHORT_MINUTES_DEFAULT,
    REMINDER_SNOOZE_WINDOW_HOURS_DEFAULT,
    ROUTINE_WEBHOOK_MAX_BODY_BYTES_DEFAULT,
    ROUTINE_WEBHOOK_MAX_PENDING_DEFAULT,
    ROUTINE_WEBHOOK_MAX_PER_RUN_DEFAULT,
    ROUTINE_WEBHOOK_RATE_PER_MINUTE_DEFAULT,
    SCHEDULED_ACTIONS_BIRTHDAY_CHECK_MINUTES_DEFAULT,
    SCHEDULED_ACTIONS_CATCH_UP_MAX_MINUTES_DEFAULT,
    SCHEDULED_ACTIONS_CATCH_UP_MAX_MINUTES_FLOOR,
    SCHEDULED_ACTIONS_CONDITION_CHECK_MINUTES_DEFAULT,
    SCHEDULED_ACTIONS_CONDITION_MAX_FIRES_PER_DAY_DEFAULT,
    SCHEDULED_ACTIONS_EXECUTION_TIMEOUT_SECONDS,
    SCHEDULED_ACTIONS_MAX_CONCURRENCY,
    SCHEDULED_ACTIONS_MAX_TIMES_PER_DAY_CEILING,
    SCHEDULED_ACTIONS_MAX_TIMES_PER_DAY_DEFAULT,
    SCHEDULED_ACTIONS_MIN_STEP_MINUTES_DEFAULT,
    SCHEDULED_ACTIONS_MIN_STEP_MINUTES_FLOOR,
    SCHEDULED_ACTIONS_PAGE_CHECK_MINUTES_DEFAULT,
    SCHEDULED_ACTIONS_QUOTA_NOTICE_COOLDOWN_HOURS_DEFAULT,
    SCHEDULED_ACTIONS_RUNS_RETENTION_DAYS,
    SCHEDULED_ACTIONS_STALE_TIMEOUT_MINUTES,
    SCHEDULED_ACTIONS_WEATHER_CHECK_MINUTES_DEFAULT,
    SCHEDULED_ACTIONS_WEATHER_HORIZON_HOURS_DEFAULT,
    SCHEDULED_ACTIONS_WEATHER_HORIZON_HOURS_MAX,
    SCHEDULED_ACTIONS_WEATHER_MIN_PRECIPITATION_PERCENT_DEFAULT,
    SCHEDULER_AGENDA_PUBLISH_INTERVAL_SECONDS_DEFAULT,
)


class SchedulerSettings(BaseSettings):
    """Settings for background scheduling (APScheduler-driven jobs)."""

    # ========================================================================
    # Scheduled Actions Executor
    # ========================================================================

    scheduled_actions_execution_timeout_seconds: int = Field(
        default=SCHEDULED_ACTIONS_EXECUTION_TIMEOUT_SECONDS,
        ge=30,
        le=1800,
        description=(
            "Wall-clock budget of ONE attempt of a routine, never below the "
            "model calls of one turn as configured in admin-llm-config (ADR-221). "
            "Beyond it, the attempt is forcibly cancelled and recorded as a "
            "FAILURE in scheduled_action_runs (ADR-265). "
            "Symptom if too low: legitimate actions (long LLM-bound prompts) "
            "fail with TIMEOUT. Symptom if too high: a stuck action keeps a "
            "worker slot busy, delaying subsequent triggers."
        ),
    )

    scheduled_actions_max_concurrency: int = Field(
        default=SCHEDULED_ACTIONS_MAX_CONCURRENCY,
        ge=1,
        le=20,
        description=(
            "How many actions of one batch the executor may run at the same "
            "time. Each action is an LLM call and opens its OWN database "
            "session, so concurrency is safe here. "
            "Symptom if too low: a long batch serialises past the 60s tick and "
            "APScheduler drops the following ticks (max_instances=1), delaying "
            "actions that were due. Symptom if too high: a batch bursts against "
            "the LLM provider and the connection pool. Set to 1 to restore the "
            "strictly sequential behaviour."
        ),
    )

    scheduled_actions_runs_retention_days: int = Field(
        default=SCHEDULED_ACTIONS_RUNS_RETENTION_DAYS,
        ge=7,
        le=3650,
        description=(
            "How many days of routine run history (scheduled_action_runs) are "
            "kept. The weekly timeline reads the current week only; older rows "
            "are purged at every executor tick. Symptom if too low: the export "
            "of a user's own execution history is short. Symptom if too high: "
            "the table grows with every routine of every account."
        ),
    )

    # ------------------------------------------------------------------------
    # Time routines (ADR-268 amendment 2026-10-30): what a schedule may ask.
    # Read through scheduled_actions.recurrence_limits alone — the creation
    # rule, the update schema, the chat tool and its manifest, and the list
    # the form reads.
    # ------------------------------------------------------------------------

    scheduled_actions_min_step_minutes: int = Field(
        default=SCHEDULED_ACTIONS_MIN_STEP_MINUTES_DEFAULT,
        ge=SCHEDULED_ACTIONS_MIN_STEP_MINUTES_FLOOR,
        le=24 * 60,
        description=(
            "Shortest step of a routine repeating « at a regular interval », in "
            "minutes. Every run is a full agent turn billed to its owner. A run "
            "that outlasts the step is never doubled: the routine is busy, and "
            "the next run is the next slot after it ends. Symptom if too low: "
            "the cost of a routine multiplies (every 5 minutes all day is 288 "
            "turns). Symptom if too high: a routine cannot follow a fast-moving "
            "source."
        ),
    )

    scheduled_actions_max_times_per_day: int = Field(
        default=SCHEDULED_ACTIONS_MAX_TIMES_PER_DAY_DEFAULT,
        ge=1,
        le=SCHEDULED_ACTIONS_MAX_TIMES_PER_DAY_CEILING,
        description=(
            "Most runs one time routine may declare in a day, whether as set "
            "times or as a step inside a window; every run is a full agent turn. "
            "Together with SCHEDULED_ACTIONS_MIN_STEP_MINUTES it bounds a day: "
            "every 5 minutes all day needs 288. Symptom if too low: a dense "
            "schedule is refused. Symptom if too high: one routine can spend a "
            "day's budget."
        ),
    )

    # ------------------------------------------------------------------------
    # Condition routines (ADR-322): the system's clock, not the person's
    # ------------------------------------------------------------------------

    scheduled_actions_condition_check_minutes: int = Field(
        default=SCHEDULED_ACTIONS_CONDITION_CHECK_MINUTES_DEFAULT,
        ge=5,
        le=1440,
        description=(
            "How often a condition routine reading the person's mail, tasks, "
            "calendar or documents — or LIA's own records of their News, SMS, "
            "health measures and workboard — is checked, day and night. Each routine is "
            "phase-shifted by its own id so checks never align. Never shorter "
            "than the cache its source reads through, when it has one (the "
            "mail search: the effective interval is the larger of the two). "
            "Symptom if too low: more provider calls and more consultation "
            "rows for no fresher answer. Symptom if too high: a watched fact "
            "is announced later."
        ),
    )

    scheduled_actions_page_check_minutes: int = Field(
        default=SCHEDULED_ACTIONS_PAGE_CHECK_MINUTES_DEFAULT,
        ge=15,
        le=1440,
        description=(
            "How often a page-change routine reads its public page (ADR-387): two "
            "requests per check, one after the other (the lines both show are "
            "watched), no model, phase-shifted per routine. Symptom if too "
            "low: the watched sites see more requests, and a page that changes "
            "constantly reaches the daily cap of runs sooner. Symptom if too high: "
            "a change (a price, a stock) is announced later."
        ),
    )

    scheduled_actions_birthday_check_minutes: int = Field(
        default=SCHEDULED_ACTIONS_BIRTHDAY_CHECK_MINUTES_DEFAULT,
        ge=60,
        le=1440,
        description=(
            "How often a birthday routine reads the person's contact book "
            "(ADR-322 amendment 2026-12-04). A birthday changes with the day: "
            "the book is read a few times a day, never every ten minutes. "
            "Symptom if too low: one provider read of the whole book per check "
            "for an answer that cannot have changed. Symptom if too high: a "
            "birthday is announced later in its day."
        ),
    )

    scheduled_actions_weather_check_minutes: int = Field(
        default=SCHEDULED_ACTIONS_WEATHER_CHECK_MINUTES_DEFAULT,
        ge=10,
        le=1440,
        description=(
            "How often a weather-change routine is checked. It reads Google "
            "Weather's hourly forecast, and every check is two billed calls on "
            "the deployment's key, attributed to the routine's owner. Never "
            "longer than SCHEDULED_ACTIONS_WEATHER_HORIZON_HOURS (refused at "
            "boot): the hours between two checks' windows would be read by nobody."
        ),
    )

    scheduled_actions_weather_horizon_hours: int = Field(
        default=SCHEDULED_ACTIONS_WEATHER_HORIZON_HOURS_DEFAULT,
        ge=1,
        le=SCHEDULED_ACTIONS_WEATHER_HORIZON_HOURS_MAX,
        description=(
            "How far ahead a weather-change routine looks for rain, drizzle, "
            "snow or a thunderstorm, in hours. The hour under way counts. "
            "Symptom if too high: a change announced hours before it matters, "
            "and forecasts that move before it comes. Symptom if too low: the "
            "announcement arrives too late to act on."
        ),
    )

    scheduled_actions_weather_min_precipitation_percent: int = Field(
        default=SCHEDULED_ACTIONS_WEATHER_MIN_PRECIPITATION_PERCENT_DEFAULT,
        ge=0,
        le=99,
        description=(
            "A forecast hour triggers a weather-change routine only when its "
            "precipitation probability is STRICTLY above this percentage; an "
            "hour the provider gives no probability for never does. Symptom if "
            "too low: a routine fires on a mere chance of showers. Symptom if "
            "too high: only near-certain changes are announced."
        ),
    )

    scheduled_actions_condition_max_fires_per_day: int = Field(
        default=SCHEDULED_ACTIONS_CONDITION_MAX_FIRES_PER_DAY_DEFAULT,
        ge=1,
        le=96,
        description=(
            "Most runs one condition routine may start in one local day. A new "
            "fact past the cap is not dropped: it stays new and runs on the "
            "next day's first check if it still holds. Symptom if too low: a "
            "busy watch falls silent until midnight. Symptom if too high: a "
            "flapping source becomes a stream of pipelines and notifications."
        ),
    )

    scheduled_actions_quota_notice_cooldown_hours: int = Field(
        default=SCHEDULED_ACTIONS_QUOTA_NOTICE_COOLDOWN_HOURS_DEFAULT,
        ge=1,
        le=720,
        description=(
            "How long an account is not told again that its usage ceiling stood "
            "its routines aside. The notice is the ACCOUNT's, claimed once per "
            "window whichever routine met the ceiling first; every skipped slot "
            "still shows its reason on the week. Symptom if too low: an account "
            "blocked for days is reminded at every window. Symptom if too high: "
            "a second, later block within the window goes unannounced."
        ),
    )

    scheduled_actions_catch_up_max_minutes: int = Field(
        default=SCHEDULED_ACTIONS_CATCH_UP_MAX_MINUTES_DEFAULT,
        ge=SCHEDULED_ACTIONS_CATCH_UP_MAX_MINUTES_FLOOR,
        le=1440,
        description=(
            "Longest an occurrence of a time routine may start late. A due "
            "occurrence is caught up inside half the gap to the one that follows "
            "it, capped by this maximum; past it the occurrence is recorded as "
            "missed and the routine re-arms. An account found busy is waited for "
            "inside the same window. Symptom if too low: a routine due during a "
            "short outage or a long chat turn is skipped. Symptom if too high: "
            "a morning routine answers in the afternoon after an outage."
        ),
    )

    reminder_processing_stale_timeout_minutes: int = Field(
        default=REMINDER_PROCESSING_STALE_TIMEOUT_MINUTES_DEFAULT,
        ge=1,
        le=120,
        description=(
            "Recovery threshold for reminder claims (ADR-304). A reminder is "
            "claimed (PROCESSING, committed) before it is notified; one still "
            "PROCESSING past this duration was abandoned by a crash and is "
            "released to PENDING at the next tick. MUST exceed the time one "
            "notification can take (message generation + push), or a live "
            "claim is released under its worker and the reminder sent twice."
        ),
    )

    reminder_snooze_window_hours: int = Field(
        default=REMINDER_SNOOZE_WINDOW_HOURS_DEFAULT,
        ge=1,
        le=168,
        description=(
            "How long a fired reminder can still be postponed from its "
            "notification (ADR-268 amendment 2026-11-16). Each firing is kept "
            "this long, then purged; a press after it answers « expired ». "
            "Symptom if too low: a notification read in the morning can no "
            "longer be postponed. Symptom if too high: firings are kept longer, "
            "nothing else."
        ),
    )

    reminder_snooze_short_minutes: int = Field(
        default=REMINDER_SNOOZE_SHORT_MINUTES_DEFAULT,
        ge=1,
        le=720,
        description=(
            "The short postponement a fired reminder offers (« in 10 min »), on "
            "every surface: the chat bubble, the toast, the web push and Telegram. "
            "Must stay below REMINDER_SNOOZE_LONG_MINUTES."
        ),
    )

    reminder_snooze_long_minutes: int = Field(
        default=REMINDER_SNOOZE_LONG_MINUTES_DEFAULT,
        ge=2,
        le=1440,
        description=(
            "The long postponement a fired reminder offers (« in 1 h »), on the "
            "same surfaces as the short one."
        ),
    )

    reminder_snooze_morning_hour: int = Field(
        default=REMINDER_SNOOZE_MORNING_HOUR_DEFAULT,
        ge=0,
        le=23,
        description=(
            "The hour « tomorrow morning » means, on the account's wall clock, "
            "for a postponed reminder. Pressed before the end of the night it "
            "is that same morning."
        ),
    )

    scheduled_actions_stale_timeout_minutes: int = Field(
        default=SCHEDULED_ACTIONS_STALE_TIMEOUT_MINUTES,
        ge=1,
        le=120,
        description=(
            "Recovery threshold for stale scheduled actions. An action whose "
            "reservation was not renewed for this long is reset to 'active' by "
            "recover_stale_executing(), called at every scheduler tick. The "
            "executor never applies less than the worst case of a run (every "
            "attempt at its bound plus the pauses), whatever this value: a "
            "lower one would hand a live run's routine to the next tick."
        ),
    )

    # ========================================================================
    # A signed call starts a routine (ADR-386)
    # ========================================================================

    routine_webhooks_enabled: bool = Field(
        default=True,
        description=(
            "Deployment ceiling of the routines another system starts with a "
            "signed call (ADR-386). Off: the public address refuses every call, "
            "the routine form offers no third clock, the assistant creates none "
            "and a run serves nothing — the routines, their addresses and the "
            "calls already accepted stay recorded. The operator switch acts "
            "inside it. Nothing is exposed until a person creates such a routine."
        ),
    )

    routine_webhook_max_body_bytes: int = Field(
        default=ROUTINE_WEBHOOK_MAX_BODY_BYTES_DEFAULT,
        ge=1_024,
        le=1_048_576,
        description=(
            "Largest body a routine's address accepts, in bytes; a larger call is "
            "answered 413 before anything is stored. Symptom if too low: a sender "
            "with a rich payload (a code forge's push) is refused. Symptom if too "
            "high: each waiting call keeps more in the database and in the run's "
            "context (a run is shown a bounded excerpt of each)."
        ),
    )

    routine_webhook_max_pending: int = Field(
        default=ROUTINE_WEBHOOK_MAX_PENDING_DEFAULT,
        ge=1,
        le=500,
        description=(
            "Calls one routine keeps waiting for its runs; a further call is "
            "answered 429 until a run serves some. Symptom if too low: a burst "
            "from a chatty sender is refused. Symptom if too high: a routine "
            "whose runs fail keeps a long backlog to replay."
        ),
    )

    routine_webhook_rate_per_minute: int = Field(
        default=ROUTINE_WEBHOOK_RATE_PER_MINUTE_DEFAULT,
        ge=1,
        le=600,
        description=(
            "Calls one routine address accepts a minute (sliding window); past it "
            "the sender is answered 429 with Retry-After. Symptom if too low: a "
            "legitimate burst is refused. Symptom if too high: a sender in a loop "
            "fills the waiting calls faster than runs serve them."
        ),
    )

    routine_webhook_max_per_run: int = Field(
        default=ROUTINE_WEBHOOK_MAX_PER_RUN_DEFAULT,
        ge=1,
        le=50,
        description=(
            "Waiting calls one run of a routine serves, oldest first; the rest "
            "wait for the next run, armed at once. Symptom if too low: a burst "
            "takes many runs (and many answers) to drain. Symptom if too high: "
            "one run reads a long context of calls."
        ),
    )

    scheduler_agenda_publish_interval_seconds: int = Field(
        default=SCHEDULER_AGENDA_PUBLISH_INTERVAL_SECONDS_DEFAULT,
        ge=15,
        le=600,
        description=(
            "How often the scheduler's leader publishes the jobs' agenda for the "
            "administration (ADR-046 amendment 2026-12-04); a snapshot outlives "
            "three publications. Symptom if too high: a next run shown already "
            "past for longer, and a stopped leader said later."
        ),
    )

    @model_validator(mode="after")
    def _weather_checks_leave_no_hour_unread(self) -> SchedulerSettings:
        """Refuse weather checks further apart than the horizon they read.

        A check at T reads the changes due up to T + horizon; the next one, at
        T + interval, starts there only if the interval is not longer. Past
        it, a shower in between is announced by no check at all.
        """
        horizon_minutes = self.scheduled_actions_weather_horizon_hours * 60
        if self.scheduled_actions_weather_check_minutes > horizon_minutes:
            raise ValueError(
                "SCHEDULED_ACTIONS_WEATHER_CHECK_MINUTES must be <= "
                "SCHEDULED_ACTIONS_WEATHER_HORIZON_HOURS * 60 (got check="
                f"{self.scheduled_actions_weather_check_minutes}, "
                f"horizon={self.scheduled_actions_weather_horizon_hours} h)"
            )
        return self

    @model_validator(mode="after")
    def _snooze_offers_two_distinct_delays(self) -> SchedulerSettings:
        """Refuse a short postponement that is not shorter than the long one.

        The notification offers both side by side: equal or inverted, the two
        buttons say the same thing or lie about which is « later ».
        """
        if self.reminder_snooze_short_minutes >= self.reminder_snooze_long_minutes:
            raise ValueError(
                "REMINDER_SNOOZE_SHORT_MINUTES must be < REMINDER_SNOOZE_LONG_MINUTES "
                f"(got short={self.reminder_snooze_short_minutes}, "
                f"long={self.reminder_snooze_long_minutes})"
            )
        return self
