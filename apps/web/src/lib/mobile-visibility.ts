/**
 * Mobile visibility doctrine (S3) — which surfaces the narrow layout may drop.
 *
 * Product decision (2026-07-26): the desktop layout is allowed to be RICHER
 * than the mobile one. The codebase had already applied that seven times —
 * the message avatar, the per-message token counters, the audio duration, the
 * debug panel, the token toggle, the inline search field — without the rule
 * ever being written down. This table writes it down, and turns it into
 * assertions (see the sibling test) so "non-essential" cannot quietly become
 * "whatever is convenient to hide".
 *
 * The decision procedure, in order:
 *
 *   Q1. Could hiding it leave the user STUCK?
 *       → `blocking`. Never width-gated. A quota wall, a pending approval, a
 *         connector error: an invisible dead end is a bug, never a concession.
 *
 *   Q2. Does the information stay REACHABLE on mobile another way?
 *       → if not, it must be `substituted` (a short form, an icon with an
 *         accessible name, a popup) rather than dropped.
 *
 *   Q3. Is it OBSERVATION or ACTION?
 *       → observation and decoration may be dropped outright (`desktop-only`);
 *         an action may not, unless it carries a substitute.
 *
 * Two operational consequences, enforced by the tests:
 *  - `display:none` removes an element from the accessibility tree, so an
 *    element carrying INFORMATION is substituted, never suppressed;
 *  - a desktop-only surface that fetches, times or subscribes must be
 *    conditionally MOUNTED (matchMedia), not merely hidden in CSS — hiding it
 *    still pays the battery and the network. See `mountedOnly`.
 */

/** Why the surface exists, which decides whether it may be dropped (Q3). */
export type SurfaceKind = 'action' | 'observation' | 'decoration';

/** How the narrow layout treats it. */
export type SurfaceTier = 'blocking' | 'substituted' | 'desktop-only';

export interface MobileSurface {
  /** Stable identifier, used by the debt ratchet and the e2e probes. */
  id: string;
  /** Where it lives, for a reader who needs to find it. */
  location: string;
  kind: SurfaceKind;
  tier: SurfaceTier;
  /**
   * Narrowest query width (px) at which the surface renders in full, or `null`
   * when it renders at every width.
   */
  minWidth: number | null;
  /** A named container's width governs an embedded surface. Omitted means viewport. */
  query?: 'container';
  /** How the user reaches the same thing below `minWidth`; `null` when nothing does. */
  substitute: string | null;
  /** True when the surface is conditionally MOUNTED, not merely CSS-hidden. */
  mountedOnly?: boolean;
  /**
   * True when the surface does WORK on mount — a query, a timer, a
   * subscription, a websocket.
   *
   * `hidden` in CSS still mounts the component: it still fetches, still ticks,
   * still holds its listeners. On a phone that is battery and data spent on
   * something the user cannot see. A costly surface must therefore be
   * `mountedOnly` (matchMedia + conditional render), never merely hidden —
   * enforced in the sibling test.
   */
  costly?: boolean;
  reason: string;
}

/**
 * Surfaces whose visibility depends on the viewport.
 *
 * Scope: the authenticated application. The public landing page has its own
 * responsive design and its own overflow guard.
 */
export const MOBILE_SURFACES: readonly MobileSurface[] = [
  // ---------------------------------------------------------------- blocking
  {
    id: 'chat-usage-banner',
    location: 'components/usage/UsageBlockedBanner',
    kind: 'action',
    tier: 'blocking',
    minWidth: null,
    substitute: null,
    reason: 'The composer is disabled; without the banner the app simply looks broken.',
  },
  {
    id: 'chat-hitl-card',
    location: 'components/chat/HitlActionCard',
    kind: 'action',
    tier: 'blocking',
    minWidth: null,
    substitute: null,
    reason: 'The conversation is suspended until the user answers this card.',
  },
  {
    id: 'chat-connector-notice',
    location: 'components/chat/ConnectorNoticeBanner',
    kind: 'action',
    tier: 'blocking',
    minWidth: null,
    substitute: null,
    reason: 'Explains why an answer is incomplete and links to the reconnect flow.',
  },
  {
    id: 'header-logout',
    location: 'app/[lng]/dashboard/DashboardLayoutClient',
    kind: 'action',
    tier: 'blocking',
    minWidth: null,
    substitute: null,
    reason: 'Signing out must be possible at every width (it was not, until S10).',
  },

  // ------------------------------------------------------------- substituted
  {
    id: 'chat-search-field',
    location: 'components/chat/ChatWorkspaceToolbar',
    kind: 'action',
    tier: 'substituted',
    minWidth: 880,
    substitute: 'A 🔍 toggle unfolds the search row of ChatSearchBar.',
    reason: 'An inline search field cannot share the header row with the status pill below 880 px.',
  },
  {
    id: 'chat-reset-label',
    location: 'components/chat/DiscussionReset',
    kind: 'action',
    tier: 'substituted',
    minWidth: 640,
    query: 'container',
    substitute: 'The reset icon keeps the action, with an aria-label naming it.',
    reason:
      'The label appears when its workspace container has room, including inside World; ' +
      'the reset action stays accessible at every width.',
  },
  {
    id: 'chat-offline-label',
    location: 'components/chat/ChatWorkspaceToolbar',
    kind: 'observation',
    tier: 'substituted',
    minWidth: 640,
    query: 'container',
    substitute: 'The offline sign stays in the alert tone, its words kept as the accessible text.',
    reason:
      'The header holds six controls on one row on a phone: the pill keeps its sign and ' +
      'gives its words back when the workspace container has room.',
  },
  {
    id: 'settings-row-actions',
    location: 'components/settings/{Memory,Interests,MCPServers,ScheduledActions}Settings',
    kind: 'action',
    tier: 'substituted',
    minWidth: 1024,
    substitute: 'A per-row ⋯ button opens the same actions in a mobile dialog.',
    reason: 'Hover-revealed row actions have no equivalent on touch; the popup replaces them.',
  },

  // ------------------------------------------------------------ desktop-only
  {
    id: 'chat-discussion-chevron',
    location: 'components/chat/ConversationSwitcher',
    kind: 'decoration',
    tier: 'desktop-only',
    minWidth: 640,
    query: 'container',
    substitute: null,
    reason:
      'The arrow only decorates the discussions pill; on a phone its width goes to the title.',
  },
  {
    id: 'chat-message-avatar',
    location: 'components/chat/ChatMessage',
    kind: 'decoration',
    tier: 'desktop-only',
    minWidth: 880,
    substitute: null,
    reason: 'Purely decorative: the bubble alignment already identifies the speaker.',
  },
  {
    id: 'chat-message-token-metrics',
    location: 'components/chat/ChatMessage',
    kind: 'observation',
    tier: 'desktop-only',
    minWidth: 880,
    substitute: 'The context pill and the dashboard usage tile carry the same totals.',
    reason: 'Per-message IN/OUT/CACHE counters are analytics, not part of the conversation.',
  },
  {
    id: 'chat-message-audio-duration',
    location: 'components/chat/ChatMessage',
    kind: 'observation',
    tier: 'desktop-only',
    minWidth: 880,
    substitute: null,
    reason: 'Voice-cost telemetry; the 🎤 marker itself stays visible at every width.',
  },
  // `chat-context-pill` left this table on 2026-08-05 (owner arbitration,
  // v1.27.13): the pill now renders in the header's CENTRED group at every
  // width — its ~52 px fit the 360 px row and tap toggles the tooltip on
  // touch. A surface visible everywhere is not a conditional surface.
  {
    id: 'header-token-toggle',
    location: 'app/[lng]/dashboard/DashboardLayoutClient',
    kind: 'observation',
    tier: 'desktop-only',
    minWidth: 1536,
    substitute: 'The context pill exposes the same totals in its tooltip.',
    reason:
      'Token counters wait until 2xl: below 1536 px they compete with the destination ' +
      'and action controls for the same header row.',
  },
  {
    id: 'chat-debug-panel',
    location: 'components/debug/{visibility,DebugObservationBoundary}',
    kind: 'observation',
    tier: 'substituted',
    minWidth: 1024,
    substitute: 'The same explicit toggle opens the diagnostic view in a mobile dialog.',
    mountedOnly: true,
    costly: true,
    reason:
      'Authorized observation is mounted only while explicitly open on a visible surface. ' +
      'The media query chooses a resizable desktop pane or a mobile dialog; either layout ' +
      'stops its diagnostic owner when hidden.',
  },
  {
    id: 'meeting-recorder-control',
    location: 'app/[lng]/dashboard/DashboardLayoutClient',
    kind: 'action',
    tier: 'substituted',
    minWidth: 1184,
    substitute:
      'The logo menu offers Record / Stop (RecorderAwareMobileNavMenu) and its trigger ' +
      'pulses red while a recording is live; the sticky banner keeps the one-tap Stop.',
    reason:
      'ADR-259: a seventh 44 px control overflows the phone header by ~26 px at 390 px ' +
      '(measured), so below the row of destinations (`dock`, 1184 px since 2026-12-01) the ' +
      'command moves into the menu the logo already opens.',
  },
  // The destination glyphs are the links themselves, not separate decoration;
  // their visibility is declared once, with the navigation they constitute.
  {
    id: 'dashboard-nav',
    location: 'app/[lng]/dashboard/DashboardLayoutClient',
    kind: 'action',
    tier: 'substituted',
    minWidth: 1184,
    substitute: 'The logo becomes a menu button (MobileNavMenu) listing the same destinations.',
    reason:
      'The complete nav row reserves space for its wave from 1184 px. It was the one ' +
      'unsubstituted amputation on this table — every section change detoured through the ' +
      'home page — until A2 turned the logo, already the only landmark up there, into the ' +
      'entry point rather than adding a burger the row has no width for. R01 raised the ' +
      'boundary from 768 to 1024: with the fifth destination (Knowledge spaces) the ' +
      'fr/de/es/it labels clip in the 768–1024 band (measured by the reachability spec). ' +
      'The owner raised it to 1064 px on 2026-11-26: the then-widest ' +
      'row ran 24 px under the controls at 1024 px. The 2026-12-01 complete-row proof ' +
      'includes News and Media and moves the dock boundary to 1184 px, retaining the logo menu.',
  },
] as const;

/**
 * Surfaces knowingly hidden on mobile with NO substitute, despite carrying an
 * action. Shrink-only: an entry may be removed once a substitute ships, never
 * added — a new entry is a new functional amputation on small screens.
 *
 * Empty since A2 shipped the mobile nav menu. Keeping the list (rather than
 * deleting the concept) is what makes the next amputation a deliberate,
 * reviewable act instead of a silent one.
 */
export const KNOWN_UNSUBSTITUTED: readonly string[] = [];

/**
 * What a uniform available width loses compared with the full layout.
 *
 * Args:
 *   width: Query width in CSS pixels, used for both viewport and container simulations.
 *
 * Returns:
 *   The surfaces that do not render at that width, in declaration order.
 */
export function surfacesHiddenBelow(width: number): MobileSurface[] {
  return MOBILE_SURFACES.filter(s => s.minWidth !== null && width < s.minWidth);
}
