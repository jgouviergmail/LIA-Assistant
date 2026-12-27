/**
 * The `/api/v1/config` wire shape, apart from the hook that reads it: a fixture, a test
 * or a capture can name it without importing React through `useAppConfig`.
 */

import type { ConversationCatalogueConfig } from '@/types/conversation';

/** Shape of the backend `/api/v1/config` response. */
export interface AppConfig {
  conversations?: ConversationCatalogueConfig;
  route_maps?: { enabled: boolean; estimated_cost_eur?: string };
  place_maps?: { enabled: boolean; estimated_cost_eur?: string };
  sse: {
    heartbeat_interval_seconds: number;
  };
  rate_limits: {
    enabled: boolean;
    per_minute: number;
    burst: number;
  };
  /**
   * What an upload takes (ADR-295 amendment 2026-11-12); absent on an API that
   * predates it — the composer then keeps its historical images and PDFs.
   */
  attachments?: {
    image_types: string[];
    document_extensions: string[];
  };
  i18n: {
    supported_languages: string[];
    default_language: string;
  };
  features: {
    language_quarter_enabled?: boolean;
    theatre_enabled?: boolean;
    world_enabled?: boolean;
    world_arcade_enabled?: boolean;
    // LIA's remarks in the world may be written by a model, a lot of this many stops at a time.
    world_remarks_enabled?: boolean;
    world_remarks_lot_size?: number;
    interactive_route_maps_enabled?: boolean;
    tool_approval_enabled: boolean;
    attachments_enabled: boolean;
    rag_spaces_enabled: boolean;
    rag_spaces_embedding_model: string;
    // Mail source (ADR-262) — gates the « Gmail labels » section of a space.
    rag_spaces_mail_sync_enabled?: boolean;
    journals_enabled: boolean;
    // UXR Lot 6 (A10) — additive instance flags (gate-keeper ADR-061).
    // The home address: its deployment ceiling (Google Places, ADR-307).
    home_address_enabled?: boolean;
    channels_enabled?: boolean;
    /** ntfy (ADR-391): the deployment offers notifications through ntfy. */
    ntfy_enabled?: boolean;
    /** External access (spec 2026-11-29): the deployment lets a person's devices call LIA. */
    external_access_enabled?: boolean;
    /**
     * External access (Audio Direct) (spec 2026-12-15): the deployment lets a person's device
     * hold a Live direct session with a key of its own (its flag, Live and the ceiling above).
     */
    external_access_audio_direct_enabled?: boolean;
    /** ADR-406: the banner of unread notifications, and its column in the grid. */
    notification_banner_enabled?: boolean;
    heartbeat_enabled?: boolean;
    skills_enabled?: boolean;
    open_loops_enabled?: boolean;
    // Habits program (ADR-214) — gates the « Habitudes » settings section.
    habits_enabled?: boolean;
    // Peers program — gates the « Connexions » settings section.
    peers_enabled?: boolean;
    // Activity timeline (Lot 1-A1) — gates its entry links.
    activity_timeline_enabled?: boolean;
    // Meeting recording & minutes (ADR-258) — gates the composer entry and the recorder.
    meetings_enabled?: boolean;
    // Importing a meeting from a file (2026-10-24) — gates the « Import » actions.
    meetings_import_enabled?: boolean;
    sms_enabled?: boolean;
    // The workboard (ADR-276) — gates its header destination, its hub section
    // and the board page itself. Published by the API since lot 1.
    workboard_enabled?: boolean;
    writing_enabled?: boolean;
    writing_docx_enabled?: boolean;
    // Message bookmarks (ADR-282) — the deployment ceiling of the « Bookmarks » tab;
    // the bubble reads the effective state in `capabilities.bookmarks`
    // (`bookmarkKeepingAvailable`).
    bookmarks_enabled?: boolean;
    // Sandbox egress (ADR-298) — gates the « Sandbox network » settings section.
    python_sandbox_egress_enabled?: boolean;
    /** ADR-059: the browser is mounted (the kept sign-ins are listed with it, ADR-403). */
    browser_enabled?: boolean;
    // Live voice mode (ADR-299) — gates the Live button, the « Live mode »
    // settings section and the Live connector group.
    live_enabled?: boolean;
    avatar_enabled?: boolean;
    // Sending by e-mail (ADR-321) — the deployment ceiling of every « Send by
    // e-mail » action; the effective state is `capabilities.email_share`.
    email_share_enabled?: boolean;
    // LIA's own mailbox (spec 2026-12-23) — the deployment ceiling of its card in the
    // connectors; the effective state is `capabilities.lia_mailbox`.
    lia_mailbox_enabled?: boolean;
    // Accounts a model lives in (spec 2026-12-22) — the deployment ceiling of their
    // administration and of an account's own notebook; whether a session may start now
    // is `capabilities.resident`.
    resident_enabled?: boolean;
    // Personal radio (ADR-324) — the deployment ceiling of the player, the radio
    // page and its settings; the effective state is `capabilities.radio`.
    radio_enabled?: boolean;
    // Skill library (ADR-327) — the deployment ceiling of « Find skills »; the
    // effective state is `capabilities.skill_library` (with `capabilities.skills`).
    skill_library_enabled?: boolean;
    // The « Tools » section (ADR-369) — the deployment ceiling of the header
    // destination and its pages; the effective state is `capabilities.workbench`.
    workbench_enabled?: boolean;
    // What LIA does from the Tools (ADR-372) — the deployment ceiling; the effective
    // state is `capabilities.tool_assists`.
    tool_assists_enabled?: boolean;
    // A routine started by a signed call (ADR-386) — the deployment ceiling of the
    // routine form's third clock; the effective state is `capabilities.routine_webhooks`.
    routine_webhooks_enabled?: boolean;
    // Composio (ADR-413) — the deployment ceiling of its connector and its catalogue;
    // the effective state is `capabilities.composio`.
    composio_enabled?: boolean;
    // Weather alerts (2026-11-20): the deployment ceiling of their settings section;
    // the effective state is `capabilities.weather_alerts`.
    weather_alerts_enabled?: boolean;
    // The inbox analysis of the Tools (2026-11-24): the deployment ceiling that mounts its
    // panel above the mailbox; the effective state is `capabilities.mail_analysis`.
    mail_analysis_enabled?: boolean;
    // The Media section (2026-11-26): the deployment ceiling of its destination and
    // its settings; the effective state is `capabilities.media`.
    media_enabled?: boolean;
    // The feed (ADR-422): the deployment ceiling of its destination and its settings;
    // the effective state is `capabilities.feed`.
    feed_enabled?: boolean;
    // Its AI (lot H): the deployment ceiling of every AI control of the page; the
    // effective state is `capabilities.media_ai`.
    media_ai_enabled?: boolean;
    /** Deployment ceilings; the effective operator values live in capabilities. */
    news_enabled?: boolean;
    news_ai_enabled?: boolean;
    // Telephony — what mounts its routes. A stored key stays removable under
    // the operator's switch (ADR-280); the effective state is `capabilities.telephony`.
    telephony_enabled?: boolean;
    // Personal MCP servers — what mounts THEIR router, which is not the ceiling
    // of the MCP capability (the instance's own servers): `capabilities.mcp`
    // alone cannot say this router is absent.
    mcp_user_enabled?: boolean;
  };
  // Every capability of the registry with its EFFECTIVE state (deployment
  // ceiling AND operator switch), keyed like `capabilities.items.<key>`.
  // Read server-side by the instance that advertises this one as its
  // demonstrator (`product/demo_capabilities.py`) and relayed to its
  // landing; optional here because an older API omits it.
  capabilities?: Record<string, { enabled: boolean; family: string }>;
  api_version: string;
}
