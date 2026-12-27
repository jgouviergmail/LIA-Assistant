"""
Data Registry Prometheus Metrics.

Defines metrics for monitoring the Data Registry system (rich frontend rendering).
All metrics use appropriate prefixes for easy identification in Grafana.

Metric Categories:
1. Registry: Track what the data registry holds and expires
2. Skills, peers, proactivity: the counters those features record through here
3. Checkpoints: Track the size of the checkpoint tables

Usage:
    from src.infrastructure.observability.metrics_registry import registry_expired_total

    registry_expired_total.labels(type="CONTACT").inc()

A metric lives here only while something writes it: the tool-execution, HITL,
SSE and query-engine families this module declared until 2026-12-03 had helper
functions nobody called, and their panels drew nothing for as long. Tool runs
are counted by ``agent_tool_invocations_total``, the questions asked by
``registry_hitl_interrupts_total``, stream chunks by
``langgraph_streaming_chunks_total``.
"""

from prometheus_client import Counter, Gauge, Histogram

# ============================================================================
# REGISTRY METRICS
# ============================================================================

registry_size = Gauge(
    "registry_size",
    "Current number of items in data registry per thread",
    ["thread_id"],
    # mostrecent: all workers write the single fixed label "aggregated"; livesum would
    # add unrelated per-worker last-reduce sizes. mostrecent preserves the existing
    # single-process behaviour (the size of the most recent reduce). NOTE: this gauge
    # is a per-reduce snapshot, not a true live registry count — a faithful "items
    # currently in registry" metric would need an add/remove (inc/dec) lifecycle.
    multiprocess_mode="mostrecent",
)

registry_expired_total = Counter(
    "registry_expired_total",
    "Total items expired/removed from data registry",
    ["type"],
)

widget_sentinels_stripped_total = Counter(
    "widget_sentinels_stripped_total",
    (
        "Widget sentinels authored by the LLM and removed before injection. "
        "Sentinels are host-owned: a non-zero rate means the model is still "
        "imitating them from context, and would produce duplicate or stale "
        "(phantom) widgets without the strip."
    ),
    ["source"],  # response_llm | react_history | agent_results
)

html_response_structure_answers_total = Counter(
    "html_response_structure_answers_total",
    (
        "Model-authored HTML answers (a lia-response document) by the verdict of "
        "the structure normaliser: conformant to the declared vocabulary, or "
        "repaired. The repaired share is the rate at which the response model "
        "departs from the vocabulary: it moves when a slot changes model."
    ),
    ["verdict"],  # conformant | repaired
)

html_response_structure_repairs_total = Counter(
    "html_response_structure_repairs_total",
    (
        "Repairs the structure normaliser applied to model-authored HTML "
        "answers, by kind (StructureRepair): what the model got wrong."
    ),
    ["kind"],
)

skill_detection_suppressed_total = Counter(
    "skill_detection_suppressed_total",
    (
        "Skill detections discarded because they contradicted the analyzer's "
        "own verdict on the same output (e.g. skill_name filled while the "
        "primary domain is an MCP domain). A rising rate flags analyzer-LLM "
        "incoherence; each suppression is also logged with the pair."
    ),
    ["reason"],  # mcp_domain | page_domain | sentinel_name | unknown_skill
)

skill_detection_retained_total = Counter(
    "skill_detection_retained_total",
    (
        "Skill detections that survived every filter and steered the turn. "
        "The counterpart of skill_detection_suppressed_total: a skill firing "
        "on a domain it has no business with (e.g. skill-generator on "
        "image_generation, production 2026-07-27) shows up here and nowhere "
        "else. `skill_name` is the system-skill name, or `_user` for every "
        "user-imported one: those names are user-controlled free text, so "
        "labelling by them would grow the series count with each import. The "
        "paired `skill_detection_retained` log keeps the exact name."
    ),
    ["skill_name", "primary_domain"],
)

oauth_health_notification_skipped_total = Counter(
    "oauth_health_notification_skipped_total",
    (
        "Reconnection reminders the health check chose NOT to send, one per "
        "authorization whose connectors are in ERROR. "
        "`cooldown` is correct behaviour (anti-spam window, hours long); "
        "`user_unavailable` means the owner is deactivated or gone. Without "
        "this split, `notified=0` beside `error=5` is unreadable — measured "
        "2026-07-30, where telling the two apart took reading the Redis "
        "keyspace and dating a key by its remaining TTL."
    ),
    ["reason"],  # cooldown | user_unavailable
)

peer_domain_correction_total = Counter(
    "peer_domain_correction_total",
    (
        "Turns where the deterministic guard added the `peer` domain because a "
        "connected user was named and the analyzer LLM had answered with a "
        "peer-confusable domain instead (event/task/contact). Measured "
        "2026-07-30: the same sentence routed `peer` once in four, and the "
        "three misroutes each planned over the ASKING user's own calendar. A "
        "rate that stays high means the prompt-awareness layer is not doing "
        "its job and the guard is carrying the feature alone; a rate that "
        "falls to zero after a prompt change is what proves the fix landed. "
        "No peer name is labelled — those are PII."
    ),
    ["primary_domain"],
)

skill_runner_outcomes_total = Counter(
    "skill_runner_outcomes_total",
    (
        "Script-skill runner outcomes in the response node. A runner that "
        "called no tool (`no_tool_call`) answered in prose for a skill whose "
        "point is its script — production 2026-09-20: misled by an earlier "
        "text game in the history, and its result was dropped in silence. "
        "The instructions then fall back to the passive injection; `error` "
        "is the runner raising."
    ),
    ["outcome"],  # tools_called | no_tool_call | error
)

skill_url_imports_total = Counter(
    "skill_url_imports_total",
    (
        "URL-sourced skill imports by outcome (UXR Lot 10/B12). 'blocked' "
        "covers SSRF refusals and redirects; 'pipeline_rejected' means the "
        "fetch succeeded but the hardened import pipeline refused the "
        "package (validation, quota, 409 conflict)."
    ),
    ["outcome"],  # ok | blocked | too_large | fetch_failed | invalid_content | pipeline_rejected
)

skill_commands_total = Counter(
    "skill_commands_total",
    (
        "Skill commands run in the throwaway container by outcome (ADR-327 lot 2): "
        "succeeded, failed (a non-zero exit), timed_out, refused (the skill and the "
        "attached files exceed the carry-in budget) or unavailable (the sandbox "
        "could not run it)."
    ),
    ["outcome"],
)

skill_library_operations_total = Counter(
    "skill_library_operations_total",
    (
        "Skill library operations by outcome (ADR-327): search, preview, install, "
        "update_preview, update, installed. The outcome is 'ok' or the stable refusal "
        "code the person was answered with (skill_library_*)."
    ),
    ["operation", "outcome"],
)

skill_command_egress_total = Counter(
    "skill_command_egress_total",
    (
        "Skill commands that declared hosts (ADR-327 lot 3, through ADR-298's proxy), by "
        "outcome: allowed (the run was served), asked (an unknown host was asked of the "
        "person), refused (invalid, not permitted, or nobody could be asked) or "
        "proxy_unavailable (the proxy could not serve the run)."
    ),
    ["outcome"],
)

skill_proposals_total = Counter(
    "skill_proposals_total",
    (
        "Skills written in the chat, proposed and installed at the person's word (ADR-327). "
        "operation: propose (the tool), read (the card), install (the card's click, or a "
        "command confirmed in the chat where no card is drawn). The outcome is 'ok', "
        "'refused' for a proposal the import checks refused, or the stable refusal code "
        "the door answered with (skill_proposal_*)."
    ),
    ["operation", "outcome"],
)

# ============================================================================
# CHECKPOINT/STATE METRICS
# ============================================================================


checkpoints_table_size_bytes = Gauge(
    "checkpoints_table_size_bytes",
    "Size of checkpoints table in bytes",
    multiprocess_mode="mostrecent",
)

# ============================================================================
# PROACTIVE TASK METRICS
# ============================================================================

proactive_task_processed_total = Counter(
    "proactive_task_processed_total",
    "Total users processed by proactive tasks",
    ["task_type"],  # task_type: interest, birthday, event, summary
)

proactive_task_success_total = Counter(
    "proactive_task_success_total",
    "Total successful proactive notifications sent",
    ["task_type"],
)

proactive_task_failed_total = Counter(
    "proactive_task_failed_total",
    "Total failed proactive task executions",
    ["task_type"],
)

proactive_task_skipped_total = Counter(
    "proactive_task_skipped_total",
    "Total skipped proactive tasks (not eligible, no target, etc.)",
    ["task_type"],
)

proactive_task_duration_seconds = Histogram(
    "proactive_task_duration_seconds",
    "Duration of proactive task batch execution",
    ["task_type"],
    buckets=[1, 5, 15, 30, 60, 120, 300, 600],  # Up to 10 minutes
)

# Interest subject-based selection (ADR-131). No subject label on any metric:
# labels are unbounded user-derived text (cardinality + content policy).
interest_selection_total = Counter(
    "interest_selection_total",
    "Interest notification selections by mode (ADR-131)",
    ["mode", "fail_open"],  # mode: uniform|subject_rarity; fail_open: true|false
)

interest_telling_outcomes_total = Counter(
    "interest_telling_outcomes_total",
    "What each draw of the interest sweep came to (ADR-407)",
    # outcome: nothing_drawable (no interest may be told now), or what preparing the
    # drawn one's telling came to: told | nothing_new | not_worth | unavailable | failed
    ["outcome"],
)

interest_subject_recluster_total = Counter(
    "interest_subject_recluster_total",
    "Subject re-clustering runs by outcome (ADR-131)",
    ["outcome"],  # success | parse_failed | error
)

interest_merge_total = Counter(
    "interest_merge_total",
    "Duplicate interests retro-merged (ADR-131)",
)

heartbeat_enrichment_total = Counter(
    "heartbeat_enrichment_total",
    "Heartbeat interest-enrichment fetches by outcome (ADR-135)",
    ["outcome"],  # success | empty | error | disabled
)

# Peers program: connection-lifecycle chat events and relayed-message
# delivery outcomes (spec §14.6 observability).
peers_events_total = Counter(
    "peers_events_total",
    "Peer connection-lifecycle events dispatched to chats",
    ["kind"],  # request_created | request_accepted | request_declined | connection_removed
)
peers_messages_total = Counter(
    "peers_messages_total",
    "Relayed peer-message delivery outcomes",
    ["outcome"],  # delivered | retried | failed | cancelled
)
peers_image_shares_total = Counter(
    "peers_image_shares_total",
    "Generated images shared with a connection (ADR-316), by outcome. 'shared' "
    "put a copy in the recipient's gallery; 'not_connected' (no accepted "
    "connection, or a block), 'not_shareable' (not the sender's generated image, "
    "expired, or its file gone) and 'quota' (a daily cap) refused before any "
    "copy; 'failed' is a copy or a write that did not complete (nothing kept).",
    ["outcome"],
)

interest_selection_eligible_subjects = Histogram(
    "interest_selection_eligible_subjects",
    "Eligible (non-cooling) subjects at selection time (ADR-131)",
    buckets=(1, 2, 3, 5, 8, 12, 20),
)

proactive_notification_channel_total = Counter(
    "proactive_notification_channel_total",
    "Total proactive notifications sent per channel",
    ["task_type", "channel"],  # channel: fcm, sse, archive
)

# ADR-406: what the person's per-event grid withheld, and the banner's notices.
notification_channel_withheld_total = Counter(
    "notification_channel_withheld_total",
    "Notifications whose channel the person switched off in the per-event grid (ADR-406)",
    ["event", "channel"],  # channel: push, toast, banner
)

notification_notices_posted_total = Counter(
    "notification_notices_posted_total",
    "Notices queued on the banner of unread notifications (ADR-406)",
    ["event"],
)

notification_notices_dismissed_total = Counter(
    "notification_notices_dismissed_total",
    "Notices read off the banner (ADR-406)",
    ["mode"],  # mode: one, all
)

proactive_tokens_total = Counter(
    "proactive_tokens_total",
    "Total tokens consumed by proactive tasks",
    ["task_type", "token_type"],  # token_type: input, output, cache
)

proactive_cost_eur_total = Counter(
    "proactive_cost_eur_total",
    "Total cost in EUR for proactive tasks",
    ["task_type"],
)

proactive_content_source_total = Counter(
    "proactive_content_source_total",
    "Total content generations by source",
    ["task_type", "source"],  # source: wikipedia, perplexity, llm_reflection
)

proactive_feedback_total = Counter(
    "proactive_feedback_total",
    "Total user feedback on proactive notifications",
    ["task_type", "feedback_type"],  # feedback_type: thumbs_up, thumbs_down, block
)

# Lot 7 (2026-08-19): bounded per-user threshold adjustments — the trace of
# the adaptive controller (one step per interval, hard bounds).
adaptive_threshold_adjustments_total = Counter(
    "adaptive_threshold_adjustments_total",
    "Adaptive per-user threshold adjustments applied",
    ["perimeter", "direction"],  # direction: up | down
)

# QW-5 (ADR-138): first direct satisfaction signal on ORDINARY assistant
# responses (proactive notifications keep proactive_feedback_total above).
response_feedback_total = Counter(
    "response_feedback_total",
    "Total user feedback on ordinary assistant responses",
    ["verdict"],  # verdict: thumbs_up, thumbs_down
)

# UXR Lot 7 (B5, ADR-139): open-loop closures by action — mirrors the
# closed_reason vocabulary (api, dismissed, conversational, expired).
open_loop_closures_total = Counter(
    "open_loop_closures_total",
    "Open-loop (commitments ledger) closures by action",
    ["action"],
)

proactive_eligibility_check_total = Counter(
    "proactive_eligibility_check_total",
    "Total eligibility checks by result",
    [
        "task_type",
        "result",
    ],  # result: eligible, feature_disabled, outside_time_window, quota_exceeded, etc.
)


def track_proactive_task_execution(
    task_type: str,
    processed: int,
    success: int,
    failed: int,
    skipped: int,
    duration_seconds: float,
) -> None:
    """
    Track a proactive task batch execution with all relevant metrics.

    Args:
        task_type: Type of proactive task (interest, birthday, etc.)
        processed: Number of users processed
        success: Number of successful notifications
        failed: Number of failures
        skipped: Number of skipped users
        duration_seconds: Batch execution duration
    """
    proactive_task_processed_total.labels(task_type=task_type).inc(processed)
    proactive_task_success_total.labels(task_type=task_type).inc(success)
    proactive_task_failed_total.labels(task_type=task_type).inc(failed)
    proactive_task_skipped_total.labels(task_type=task_type).inc(skipped)
    proactive_task_duration_seconds.labels(task_type=task_type).observe(duration_seconds)


def track_proactive_notification(
    task_type: str,
    fcm_sent: bool,
    sse_sent: bool,
    archived: bool,
) -> None:
    """
    Track a proactive notification dispatch.

    Args:
        task_type: Type of proactive task
        fcm_sent: Whether FCM was sent successfully
        sse_sent: Whether SSE was published
        archived: Whether message was archived
    """
    if fcm_sent:
        proactive_notification_channel_total.labels(task_type=task_type, channel="fcm").inc()
    if sse_sent:
        proactive_notification_channel_total.labels(task_type=task_type, channel="sse").inc()
    if archived:
        proactive_notification_channel_total.labels(task_type=task_type, channel="archive").inc()


def track_proactive_tokens(
    task_type: str,
    tokens_in: int,
    tokens_out: int,
    tokens_cache: int,
    cost_eur: float,
) -> None:
    """
    Track token usage for a proactive task.

    Args:
        task_type: Type of proactive task
        tokens_in: Input tokens consumed
        tokens_out: Output tokens generated
        tokens_cache: Cached tokens used
        cost_eur: Cost in EUR
    """
    proactive_tokens_total.labels(task_type=task_type, token_type="input").inc(tokens_in)
    proactive_tokens_total.labels(task_type=task_type, token_type="output").inc(tokens_out)
    proactive_tokens_total.labels(task_type=task_type, token_type="cache").inc(tokens_cache)
    proactive_cost_eur_total.labels(task_type=task_type).inc(cost_eur)


def track_proactive_feedback(task_type: str, feedback_type: str) -> None:
    """
    Track user feedback on a proactive notification.

    Args:
        task_type: Type of proactive task
        feedback_type: Type of feedback (thumbs_up, thumbs_down, block)
    """
    proactive_feedback_total.labels(task_type=task_type, feedback_type=feedback_type).inc()


def track_response_feedback(verdict: str) -> None:
    """
    Track user feedback on an ordinary assistant response (QW-5, ADR-138).

    Args:
        verdict: "thumbs_up" or "thumbs_down"
    """
    response_feedback_total.labels(verdict=verdict).inc()


def track_open_loop_closure(action: str, count: int = 1) -> None:
    """
    Track open-loop closures by action (UXR Lot 7, B5 / ADR-139).

    Args:
        action: "api" | "dismissed" | "conversational" | "expired"
            (bounded — mirrors the closed_reason vocabulary).
        count: Number of loops closed (batch expiry).
    """
    open_loop_closures_total.labels(action=action).inc(count)


# Lot 7-B4 (evolution program): calibration EVIDENCE for candidate adaptive
# perimeters. Registering a perimeter (bounds, target band) is an owner
# arbitration; this aggregate distribution is what the arbitration reads.
adaptive_candidate_top_score = Histogram(
    "adaptive_candidate_top_score",
    "Top similarity score observed per search, by CANDIDATE adaptive perimeter.",
    ["perimeter"],
    buckets=(0.4, 0.45, 0.5, 0.55, 0.6, 0.63, 0.65, 0.7, 0.75, 0.8, 0.9),
)
