/**
 * Settings quick search — the index behind the "Search a setting" field.
 *
 * ## Why a second table
 *
 * `settings-sections.ts` answers "where does this token land". This module
 * answers "what does the reader call it", and the two are kept in lockstep by
 * the TYPE rather than by a test: `SETTINGS_SEARCH_META` is a
 * `Record<SettingsSectionToken, …>`, so adding a deep-link token without search
 * metadata does not compile. The reverse direction cannot drift any more: the
 * master-detail page renders FROM these tables (rail, overview and pane all
 * resolve through them), so a section that neither table knows about cannot be
 * on the page at all.
 *
 * ## What it can and cannot promise
 *
 * Most sections always render. The administration entries are decidable up
 * front (`superuser` gate); of the user-facing ones that can be absent, some
 * are decidable before the section mounts:
 *
 *   - a section of ONE capability reads that capability's verdict from
 *     `/config` (`instanceFlag`: the journals, the skills, image generation,
 *     the person's phone number…);
 *   - `debug-panel` reads an admin-granted per-user flag, and only a
 *     NON-superuser gets it (a superuser has the admin debug section);
 *   - `resident-notebook` reads what the server says of the account: only one a
 *     model lives in has a notebook;
 *   - `haptics` reads the DEVICE: iOS WebKit does not implement the Vibration
 *     API, so an iPhone has no such section where an Android phone has it.
 *
 * The others (`security-auth`, `security-export`, `admin-mcp-servers`,
 * `briefing-grid`, `heartbeat`, `telephony-calls`…) return null from their own
 * data — a 404, an empty list, an instance without MFA, or simply a request
 * still in flight. They stay in the index on purpose: nothing here can observe
 * what an unmounted section would render, and guessing would trade a visible
 * dead end for an invisible one. They are marked `runtime`; the pane tells the
 * reader plainly when the destination turns out not to exist (inline empty
 * state, observation-worded). A `runtime` section of one capability still
 * names it (`flag`): « empty today » is undecidable, « closed by the
 * operator » is not.
 *
 * ## Matching
 *
 * Accent- and case-insensitive through `normalizeSearchText`, the single
 * matcher the whole search stack shares (FAQ, excerpts, highlighting, slash
 * commands). Chinese needs no special case: the haystack is matched as a
 * substring, which is what CJK without word boundaries requires anyway.
 */

import {
  SETTINGS_SECTIONS,
  type SettingsSectionTarget,
  type SettingsSectionToken,
} from '@/lib/settings-sections';
import { normalizeSearchText } from '@/lib/utils';

/** Group heading a section sits under, as keyed in `settings.groups.*`. */
export type SettingsGroupKey =
  | 'personalization'
  | 'notifications_communication'
  | 'security'
  | 'voice_media'
  | 'connections_integrations'
  | 'identity_memory'
  | 'automation_tracking'
  | 'extensions_data'
  | 'users_access'
  | 'ai_connectors'
  | 'content_extensions'
  | 'system';

/** A resolved `/config` verdict a gate can name. */
export type SettingsInstanceFlag =
  | 'openLoopsEnabled'
  | 'peersEnabled'
  | 'habitsEnabled'
  | 'weatherAlertsEnabled'
  | 'mailAnalysisEnabled'
  | 'sandboxEgressEnabled'
  | 'browserEnabled'
  | 'liveEnabled'
  | 'avatarEnabled'
  | 'radioEnabled'
  | 'mediaEnabled'
  | 'feedEnabled'
  | 'newsEnabled'
  | 'channelsEnabled'
  | 'externalAccessEnabled'
  | 'externalAudioAccessEnabled'
  | 'psycheEnabled'
  | 'journalsEnabled'
  | 'skillsEnabled'
  | 'mcpEnabled'
  | 'ragSpacesEnabled'
  | 'imageGenerationEnabled'
  | 'telephonyEnabled'
  | 'residentEnabled';

/**
 * Why a section might not be on the page.
 *
 * A decidable gate is the section's DOOR: the pane mounts nothing it rules
 * out (`SettingsPaneFrame`), so the section is listed nowhere and its module
 * is not even loaded. A section whose router refuses every route under the
 * operator's switch names its capability's verdict here — it could show
 * nothing but that refusal. A section that stays readable under the switch
 * (a record, a preference) does not: filtering it would hide what the page
 * can show.
 */
export type SettingsSectionGate =
  | { kind: 'always' }
  | { kind: 'instanceFlag'; flag: SettingsInstanceFlag }
  | { kind: 'userDebugPanel' }
  // An account a model lives in: what its notebook holds is nobody else's.
  | { kind: 'livedIn' }
  // A fact of the DEVICE, not of the account or the instance: the same person
  // has the section on their Android phone and not on their iPhone.
  | { kind: 'deviceHaptics' }
  // `flag`: an administration section of ONE capability needs the instance to
  // offer it as well.
  | { kind: 'superuser'; flag?: SettingsInstanceFlag }
  // `flag`: what the section renders is its own data's to say, but its router
  // refuses under the switch — that half of its absence is decidable.
  | { kind: 'runtime'; reason: string; flag?: SettingsInstanceFlag };

export interface SettingsSearchMeta {
  /** i18n key of the section title — the same one the section header renders. */
  titleKey: string;
  /** i18n key of the section description. */
  descriptionKey: string;
  /** i18n key of the extra search terms, a comma-separated list. */
  keywordsKey: string;
  group: SettingsGroupKey;
  gate: SettingsSectionGate;
}

/** Extra search terms, keyed by section token. */
const KEYWORDS_PREFIX = 'settings.search.keywords';

/**
 * Section token → what the reader would type to find it.
 *
 * Exhaustive by construction. Order is irrelevant here (the routing table owns
 * page order, which is what breaks score ties).
 */
export const SETTINGS_SEARCH_META: Readonly<Record<SettingsSectionToken, SettingsSearchMeta>> = {
  // ---- Preferences / Personalization
  language: {
    titleKey: 'settings.language.title',
    descriptionKey: 'settings.language.description',
    keywordsKey: `${KEYWORDS_PREFIX}.language`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  timezone: {
    titleKey: 'settings.timezone.title',
    descriptionKey: 'settings.timezone.description',
    keywordsKey: `${KEYWORDS_PREFIX}.timezone`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  location: {
    titleKey: 'settings.location.title',
    descriptionKey: 'settings.location.description',
    keywordsKey: `${KEYWORDS_PREFIX}.location`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  theme: {
    titleKey: 'settings.theme.title',
    descriptionKey: 'settings.theme.description',
    keywordsKey: `${KEYWORDS_PREFIX}.theme`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  font: {
    titleKey: 'settings.font.title',
    descriptionKey: 'settings.font.description',
    keywordsKey: `${KEYWORDS_PREFIX}.font`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  'font-size': {
    titleKey: 'settings.font_size.title',
    descriptionKey: 'settings.font_size.description',
    keywordsKey: `${KEYWORDS_PREFIX}.font-size`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  'display-mode': {
    titleKey: 'settings.preferences.display_mode.title',
    descriptionKey: 'settings.preferences.display_mode.description',
    keywordsKey: `${KEYWORDS_PREFIX}.display-mode`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  'usage-preferences': {
    titleKey: 'settings.usage_preferences.title',
    descriptionKey: 'settings.usage_preferences.description',
    keywordsKey: `${KEYWORDS_PREFIX}.usage-preferences`,
    group: 'personalization',
    gate: { kind: 'always' },
  },
  haptics: {
    titleKey: 'settings.haptics.title',
    descriptionKey: 'settings.haptics.description',
    keywordsKey: `${KEYWORDS_PREFIX}.haptics`,
    group: 'personalization',
    gate: { kind: 'deviceHaptics' },
  },
  'briefing-grid': {
    titleKey: 'settings.briefing_grid.title',
    descriptionKey: 'settings.briefing_grid.description',
    keywordsKey: `${KEYWORDS_PREFIX}.briefing-grid`,
    group: 'personalization',
    gate: { kind: 'runtime', reason: 'renders nothing until the briefing preferences load' },
  },
  'chat-shortcuts': {
    titleKey: 'settings.chat_shortcuts.title',
    descriptionKey: 'settings.chat_shortcuts.description',
    keywordsKey: `${KEYWORDS_PREFIX}.chat-shortcuts`,
    group: 'personalization',
    // `always`, unlike briefing-grid: the SECTION shell renders regardless —
    // only its body waits for the shortcuts to load.
    gate: { kind: 'always' },
  },
  'my-shortcuts': {
    titleKey: 'settings.my_shortcuts.title',
    descriptionKey: 'settings.my_shortcuts.description',
    keywordsKey: `${KEYWORDS_PREFIX}.my-shortcuts`,
    group: 'personalization',
    // The picker lists what THIS account can open; the shell itself is
    // always there (chat-shortcuts precedent).
    gate: { kind: 'always' },
  },
  // Commitments live with the other CAPABILITIES, not with display
  // preferences (2026-08-02) — right after `interests`, which is how the
  // Features tab orders them. The index is what deep links and the quick
  // search read: indexed in one group while rendered in another sends the
  // user to a tab that does not contain the section.
  'open-loops': {
    titleKey: 'settings.open_loops.title',
    descriptionKey: 'settings.open_loops.description',
    keywordsKey: `${KEYWORDS_PREFIX}.open-loops`,
    group: 'identity_memory',
    gate: { kind: 'instanceFlag', flag: 'openLoopsEnabled' },
  },
  // Learned habits (ADR-214): capability, rendered right after interests in
  // the Features tab — indexed in the same group for the same reason as
  // open-loops (index and render must agree on where the section lives).
  habits: {
    titleKey: 'settings.habits.title',
    descriptionKey: 'settings.habits.description',
    keywordsKey: `${KEYWORDS_PREFIX}.habits`,
    group: 'identity_memory',
    gate: { kind: 'instanceFlag', flag: 'habitsEnabled' },
  },

  // ---- Preferences / Notifications & Communication
  notifications: {
    titleKey: 'settings.notifications.title',
    descriptionKey: 'settings.notifications.description',
    keywordsKey: `${KEYWORDS_PREFIX}.notifications`,
    group: 'notifications_communication',
    gate: { kind: 'always' },
  },
  channels: {
    titleKey: 'settings.channels.title',
    descriptionKey: 'settings.channels.description',
    keywordsKey: `${KEYWORDS_PREFIX}.channels`,
    group: 'notifications_communication',
    gate: { kind: 'instanceFlag', flag: 'channelsEnabled' },
  },
  'external-access': {
    titleKey: 'settings.external_access.title',
    descriptionKey: 'settings.external_access.description',
    keywordsKey: `${KEYWORDS_PREFIX}.external-access`,
    group: 'notifications_communication',
    gate: { kind: 'instanceFlag', flag: 'externalAccessEnabled' },
  },
  // Its keys stay listed and revocable under the operator's switch: the deployment decides.
  'external-audio-access': {
    titleKey: 'settings.external_audio_access.title',
    descriptionKey: 'settings.external_audio_access.description',
    keywordsKey: `${KEYWORDS_PREFIX}.external-audio-access`,
    group: 'notifications_communication',
    gate: { kind: 'instanceFlag', flag: 'externalAudioAccessEnabled' },
  },
  // The feed's routes refuse under the operator's switch: its EFFECTIVE state decides.
  feed: {
    titleKey: 'feed.settings.title',
    descriptionKey: 'feed.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.feed`,
    group: 'notifications_communication',
    gate: { kind: 'instanceFlag', flag: 'feedEnabled' },
  },

  // ---- Preferences / Security
  'security-auth': {
    titleKey: 'settings.security.auth.title',
    descriptionKey: 'settings.security.auth.description',
    keywordsKey: `${KEYWORDS_PREFIX}.security-auth`,
    group: 'security',
    gate: { kind: 'runtime', reason: 'renders nothing on an instance without MFA enabled' },
  },
  'security-devices': {
    titleKey: 'settings.security.devices.title',
    descriptionKey: 'settings.security.devices.description',
    keywordsKey: `${KEYWORDS_PREFIX}.security-devices`,
    group: 'security',
    gate: { kind: 'always' },
  },
  'security-export': {
    titleKey: 'settings.security.export.title',
    descriptionKey: 'settings.security.export.description',
    keywordsKey: `${KEYWORDS_PREFIX}.security-export`,
    group: 'security',
    gate: { kind: 'runtime', reason: 'renders nothing when the export endpoint answers 404' },
  },
  // ADR-418: the grants stay listed and revocable under the operator's switch.
  'act-authorizations': {
    titleKey: 'settings.act_authorizations.title',
    descriptionKey: 'settings.act_authorizations.description',
    keywordsKey: `${KEYWORDS_PREFIX}.act-authorizations`,
    group: 'security',
    gate: { kind: 'always' },
  },
  // ADR-298: the component shows the grants, a record, under the deployment
  // flag (`capabilityMounted`) and renders nothing where it is off. In Security
  // since 2026-12-11 (owner request): what LIA may reach on the person's behalf.
  'sandbox-egress': {
    titleKey: 'settings.sandbox_egress.title',
    descriptionKey: 'settings.sandbox_egress.description',
    keywordsKey: `${KEYWORDS_PREFIX}.sandbox-egress`,
    group: 'security',
    gate: { kind: 'instanceFlag', flag: 'sandboxEgressEnabled' },
  },
  // ADR-419: the logins stay listed and deletable under the operator's switch.
  vault: {
    titleKey: 'settings.vault.title',
    descriptionKey: 'settings.vault.description',
    keywordsKey: `${KEYWORDS_PREFIX}.vault`,
    group: 'security',
    gate: { kind: 'always' },
  },
  // ADR-403: the sign-ins kept per site, a record shown with the browser. In
  // Security since 2026-12-11 (owner request), beside the vault's logins.
  'browser-sign-ins': {
    titleKey: 'settings.browser_sign_ins.title',
    descriptionKey: 'settings.browser_sign_ins.description',
    keywordsKey: `${KEYWORDS_PREFIX}.browser-sign-ins`,
    group: 'security',
    gate: { kind: 'instanceFlag', flag: 'browserEnabled' },
  },

  // ---- Preferences / Voice & Media
  'voice-mode': {
    titleKey: 'settings.voice_mode.title',
    descriptionKey: 'settings.voice_mode.description',
    keywordsKey: `${KEYWORDS_PREFIX}.voice-mode`,
    group: 'voice_media',
    gate: { kind: 'always' },
  },
  // ADR-299: the component asks whether the instance offers the live mode
  // now (`capabilityAvailable`) and renders nothing when it does not.
  'live-mode': {
    titleKey: 'settings.live_mode.title',
    descriptionKey: 'settings.live_mode.description',
    keywordsKey: `${KEYWORDS_PREFIX}.live-mode`,
    group: 'voice_media',
    gate: { kind: 'instanceFlag', flag: 'liveEnabled' },
  },
  avatar: {
    titleKey: 'settings.avatar.title',
    descriptionKey: 'settings.avatar.description',
    keywordsKey: `${KEYWORDS_PREFIX}.avatar`,
    group: 'voice_media',
    gate: { kind: 'instanceFlag', flag: 'avatarEnabled' },
  },
  radio: {
    titleKey: 'radio.settings.title',
    descriptionKey: 'radio.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.radio`,
    group: 'voice_media',
    gate: { kind: 'instanceFlag', flag: 'radioEnabled' },
  },
  // The Media section: the person's choices stay readable under the operator's switch,
  // so only the deployment flag decides whether the section exists.
  media: {
    titleKey: 'media.settings.title',
    descriptionKey: 'media.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.media`,
    group: 'voice_media',
    gate: { kind: 'instanceFlag', flag: 'mediaEnabled' },
  },
  news: {
    titleKey: 'news.settings.title',
    descriptionKey: 'news.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.news`,
    group: 'voice_media',
    gate: { kind: 'instanceFlag', flag: 'newsEnabled' },
  },
  'image-generation': {
    titleKey: 'settings.image_generation.title',
    descriptionKey: 'settings.image_generation.description',
    keywordsKey: `${KEYWORDS_PREFIX}.image-generation`,
    group: 'voice_media',
    // The options the section is built from are refused under the switch, and
    // its opt-in would offer a generator the instance has closed.
    gate: { kind: 'instanceFlag', flag: 'imageGenerationEnabled' },
  },
  // A preference, readable whatever the operator's switches say.
  documents: {
    titleKey: 'settings.documents.title',
    descriptionKey: 'settings.documents.description',
    keywordsKey: `${KEYWORDS_PREFIX}.documents`,
    group: 'voice_media',
    gate: { kind: 'always' },
  },
  'generated-assets': {
    titleKey: 'settings.generated_assets.title',
    descriptionKey: 'settings.generated_assets.description',
    keywordsKey: `${KEYWORDS_PREFIX}.generated-assets`,
    group: 'voice_media',
    gate: { kind: 'always' },
  },

  // ---- Preferences / Connections & Integrations
  connectors: {
    titleKey: 'settings.connectors.my_connectors',
    descriptionKey: 'settings.connectors.my_connectors_description',
    keywordsKey: `${KEYWORDS_PREFIX}.connectors`,
    group: 'connections_integrations',
    gate: { kind: 'always' },
  },
  'telephony-calls': {
    titleKey: 'settings.telephony.calls.title',
    descriptionKey: 'settings.telephony.calls.description',
    keywordsKey: `${KEYWORDS_PREFIX}.telephony-calls`,
    group: 'connections_integrations',
    gate: {
      kind: 'runtime',
      reason: 'renders nothing when no call was placed',
      flag: 'telephonyEnabled',
    },
  },
  'telephony-identity': {
    titleKey: 'settings.telephony.identity.title',
    descriptionKey: 'settings.telephony.identity.description',
    keywordsKey: `${KEYWORDS_PREFIX}.telephony-identity`,
    group: 'connections_integrations',
    // The stored number is a record the API serves under the switch (ADR-280).
    // There, the section shows that number alone — and nothing without one.
    gate: {
      kind: 'runtime',
      reason: 'under the operator switch, renders nothing when no number is stored',
      flag: 'telephonyEnabled',
    },
  },
  // Sits in the "connections" group because that is where the page puts it —
  // the index reports the page as it is, it does not tidy it up.
  'debug-panel': {
    titleKey: 'settings.preferences.debug.title',
    descriptionKey: 'settings.preferences.debug.description',
    keywordsKey: `${KEYWORDS_PREFIX}.debug-panel`,
    group: 'connections_integrations',
    gate: { kind: 'userDebugPanel' },
  },

  // ---- Features / Identity & Memory
  personality: {
    titleKey: 'personality.settings.title',
    descriptionKey: 'personality.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.personality`,
    group: 'identity_memory',
    gate: { kind: 'always' },
  },
  'eyes-style': {
    titleKey: 'settings.eyes_style.title',
    descriptionKey: 'settings.eyes_style.description',
    keywordsKey: `${KEYWORDS_PREFIX}.eyes-style`,
    group: 'identity_memory',
    gate: { kind: 'always' },
  },
  psyche: {
    titleKey: 'psyche.title',
    descriptionKey: 'psyche.description',
    keywordsKey: `${KEYWORDS_PREFIX}.psyche`,
    group: 'identity_memory',
    gate: { kind: 'instanceFlag', flag: 'psycheEnabled' },
  },
  journals: {
    titleKey: 'journals.title',
    descriptionKey: 'journals.description',
    keywordsKey: `${KEYWORDS_PREFIX}.journals`,
    group: 'identity_memory',
    gate: { kind: 'instanceFlag', flag: 'journalsEnabled' },
  },
  'resident-notebook': {
    titleKey: 'settings.resident_notebook.title',
    descriptionKey: 'settings.resident_notebook.description',
    keywordsKey: `${KEYWORDS_PREFIX}.resident-notebook`,
    group: 'identity_memory',
    gate: { kind: 'livedIn' },
  },
  memories: {
    titleKey: 'memories.settings.title',
    descriptionKey: 'memories.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.memories`,
    group: 'identity_memory',
    gate: { kind: 'always' },
  },
  // ADR-383: rendered right after the memories, indexed in the same group.
  'writing-style': {
    titleKey: 'settings.writing_style.title',
    descriptionKey: 'settings.writing_style.description',
    keywordsKey: `${KEYWORDS_PREFIX}.writing-style`,
    group: 'identity_memory',
    gate: { kind: 'always' },
  },
  interests: {
    titleKey: 'interests.settings.title',
    descriptionKey: 'interests.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.interests`,
    group: 'identity_memory',
    gate: { kind: 'always' },
  },
  'peer-connections': {
    titleKey: 'settings.peers.title',
    descriptionKey: 'settings.peers.description',
    keywordsKey: `${KEYWORDS_PREFIX}.peer-connections`,
    group: 'identity_memory',
    gate: { kind: 'instanceFlag', flag: 'peersEnabled' },
  },

  // ---- Features / Automation & Tracking
  'proactive-discussions': {
    titleKey: 'discussions.title',
    descriptionKey: 'discussions.description',
    keywordsKey: 'discussions.search_keywords',
    group: 'automation_tracking',
    gate: { kind: 'always' },
  },
  heartbeat: {
    titleKey: 'heartbeat.settings.title',
    descriptionKey: 'heartbeat.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.heartbeat`,
    group: 'automation_tracking',
    gate: { kind: 'runtime', reason: 'renders nothing until its own settings load' },
  },
  // Weather alerts (2026-11-20): the record stays readable under the operator's
  // switch, so only the deployment flag decides whether the section exists.
  'weather-alerts': {
    titleKey: 'settings.weather_alerts.title',
    descriptionKey: 'settings.weather_alerts.description',
    keywordsKey: `${KEYWORDS_PREFIX}.weather-alerts`,
    group: 'automation_tracking',
    gate: { kind: 'instanceFlag', flag: 'weatherAlertsEnabled' },
  },
  // The inbox analysis (L10c): the person's switches stay readable under the operator's
  // switch (turning it off is always possible), so only the deployment flag decides.
  'mail-analysis': {
    titleKey: 'workbench.mail.analysis.title',
    descriptionKey: 'settings.mail_analysis.description',
    keywordsKey: `${KEYWORDS_PREFIX}.mail-analysis`,
    group: 'automation_tracking',
    gate: { kind: 'instanceFlag', flag: 'mailAnalysisEnabled' },
  },
  'scheduled-actions': {
    titleKey: 'scheduled_actions.settings.title',
    descriptionKey: 'scheduled_actions.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.scheduled-actions`,
    group: 'automation_tracking',
    gate: { kind: 'always' },
  },
  reminders: {
    titleKey: 'reminders.settings.title',
    descriptionKey: 'reminders.settings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.reminders`,
    group: 'automation_tracking',
    gate: { kind: 'always' },
  },
  'health-metrics': {
    titleKey: 'healthMetrics.title',
    descriptionKey: 'healthMetrics.settings_description',
    keywordsKey: `${KEYWORDS_PREFIX}.health-metrics`,
    group: 'automation_tracking',
    gate: { kind: 'always' },
  },

  // ---- Features / Extensions & Data
  skills: {
    titleKey: 'settings.skills.title',
    descriptionKey: 'settings.skills.description',
    keywordsKey: `${KEYWORDS_PREFIX}.skills`,
    group: 'extensions_data',
    gate: { kind: 'instanceFlag', flag: 'skillsEnabled' },
  },
  plugins: {
    titleKey: 'settings.plugins.title',
    descriptionKey: 'settings.plugins.description',
    keywordsKey: `${KEYWORDS_PREFIX}.plugins`,
    group: 'extensions_data',
    gate: { kind: 'always' },
  },
  // Both MCP sections moved here from `connections_integrations` (2026-08-18),
  // with the page: an MCP server extends the assistant's toolbox, exactly like
  // a skill or a plugin — it is not a link to a personal account.
  'admin-mcp-servers': {
    titleKey: 'settings.admin_mcp.title',
    descriptionKey: 'settings.admin_mcp.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-mcp-servers`,
    group: 'extensions_data',
    gate: { kind: 'runtime', reason: 'renders nothing when the instance declares no MCP server' },
  },
  'mcp-servers': {
    titleKey: 'settings.mcp.title',
    descriptionKey: 'settings.mcp.description',
    keywordsKey: `${KEYWORDS_PREFIX}.mcp-servers`,
    group: 'extensions_data',
    // The personal servers' router refuses under the switch; the instance
    // servers' one (`admin-mcp-servers`, above) carries no such guard.
    gate: { kind: 'instanceFlag', flag: 'mcpEnabled' },
  },
  meetings: {
    titleKey: 'settings.meetings.title',
    descriptionKey: 'settings.meetings.description',
    keywordsKey: `${KEYWORDS_PREFIX}.meetings`,
    group: 'extensions_data',
    gate: {
      kind: 'runtime',
      reason: 'renders nothing where the instance does not offer the meetings',
    },
  },
  sms: {
    titleKey: 'sms.settings_title',
    descriptionKey: 'sms.description',
    keywordsKey: `${KEYWORDS_PREFIX}.sms`,
    group: 'extensions_data',
    gate: { kind: 'runtime', reason: 'renders nothing when the SMS capability is disabled' },
  },
  'user-consumption-export': {
    titleKey: 'settings.user.export.title',
    descriptionKey: 'settings.user.export.description',
    keywordsKey: `${KEYWORDS_PREFIX}.user-consumption-export`,
    group: 'extensions_data',
    gate: { kind: 'always' },
  },

  // ---- Administration / Users & Access (superusers only, phase 2 of ADR-172)
  'admin-users': {
    titleKey: 'settings.admin.users.title',
    descriptionKey: 'settings.admin.users.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-users`,
    group: 'users_access',
    gate: { kind: 'superuser' },
  },
  'admin-residents': {
    titleKey: 'settings.admin.residents.title',
    descriptionKey: 'settings.admin.residents.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-residents`,
    group: 'users_access',
    gate: { kind: 'superuser', flag: 'residentEnabled' },
  },
  // Also self-gates at runtime (renders nothing when the backend answers 404),
  // but `superuser` is the decidable half and the single gate a section gets;
  // the runtime half is what the "not showing here" message covers.
  'admin-usage-limits': {
    titleKey: 'usage_limits.title',
    descriptionKey: 'usage_limits.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-usage-limits`,
    group: 'users_access',
    gate: { kind: 'superuser' },
  },
  'admin-consumption-export': {
    titleKey: 'settings.admin.export.title',
    descriptionKey: 'settings.admin.export.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-consumption-export`,
    group: 'users_access',
    gate: { kind: 'superuser' },
  },
  'admin-broadcast': {
    titleKey: 'settings.admin.broadcast.title',
    descriptionKey: 'settings.admin.broadcast.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-broadcast`,
    group: 'users_access',
    gate: { kind: 'superuser' },
  },

  // ---- Administration / AI & Connectors
  'admin-connectors': {
    titleKey: 'settings.admin.connectors.title',
    descriptionKey: 'settings.admin.connectors.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-connectors`,
    group: 'ai_connectors',
    gate: { kind: 'superuser' },
  },
  'admin-llm-pricing': {
    titleKey: 'settings.admin.llm.title',
    descriptionKey: 'settings.admin.llm.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-llm-pricing`,
    group: 'ai_connectors',
    gate: { kind: 'superuser' },
  },
  'admin-google-api-pricing': {
    titleKey: 'settings.admin.google_api.title',
    descriptionKey: 'settings.admin.google_api.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-google-api-pricing`,
    group: 'ai_connectors',
    gate: { kind: 'superuser' },
  },
  'admin-image-pricing': {
    titleKey: 'settings.admin.image_pricing.title',
    descriptionKey: 'settings.admin.image_pricing.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-image-pricing`,
    group: 'ai_connectors',
    gate: { kind: 'superuser' },
  },
  'admin-llm-config': {
    titleKey: 'settings.admin.llmConfig.title',
    descriptionKey: 'settings.admin.llmConfig.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-llm-config`,
    group: 'ai_connectors',
    gate: { kind: 'superuser' },
  },
  'admin-voice-library': {
    titleKey: 'settings.admin.voiceLibrary.title',
    descriptionKey: 'settings.admin.voiceLibrary.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-voice-library`,
    group: 'ai_connectors',
    gate: { kind: 'superuser' },
  },
  'admin-jev': {
    titleKey: 'settings.admin.jev.title',
    descriptionKey: 'settings.admin.jev.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-jev`,
    group: 'ai_connectors',
    gate: { kind: 'superuser' },
  },

  // ---- Administration / Content & Extensions
  'admin-personalities': {
    titleKey: 'settings.admin.personalities.title',
    descriptionKey: 'settings.admin.personalities.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-personalities`,
    group: 'content_extensions',
    gate: { kind: 'superuser' },
  },
  'admin-skills': {
    titleKey: 'settings.skills.admin_title',
    descriptionKey: 'settings.skills.admin_description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-skills`,
    group: 'content_extensions',
    gate: { kind: 'superuser', flag: 'skillsEnabled' },
  },
  'rag-spaces-admin': {
    titleKey: 'settings.admin.ragSpaces.title',
    descriptionKey: 'settings.admin.ragSpaces.subtitle',
    keywordsKey: `${KEYWORDS_PREFIX}.rag-spaces-admin`,
    group: 'content_extensions',
    gate: { kind: 'superuser', flag: 'ragSpacesEnabled' },
  },

  // ---- Administration / System
  'admin-capabilities': {
    titleKey: 'settings.admin.capabilities.title',
    descriptionKey: 'settings.admin.capabilities.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-capabilities`,
    group: 'system',
    gate: { kind: 'superuser' },
  },
  'admin-registers': {
    titleKey: 'settings.admin.registers.title',
    descriptionKey: 'settings.admin.registers.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-registers`,
    group: 'system',
    gate: { kind: 'superuser' },
  },
  'admin-public-demo-link': {
    titleKey: 'settings.admin.publicDemoLink.title',
    descriptionKey: 'settings.admin.publicDemoLink.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-public-demo-link`,
    group: 'system',
    gate: { kind: 'superuser' },
  },
  'admin-diagnostics': {
    titleKey: 'settings.admin.diagnostics.title',
    descriptionKey: 'settings.admin.diagnostics.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-diagnostics`,
    group: 'system',
    gate: { kind: 'superuser' },
  },
  'admin-scheduler': {
    titleKey: 'settings.admin.scheduler.title',
    descriptionKey: 'settings.admin.scheduler.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-scheduler`,
    group: 'system',
    gate: { kind: 'superuser' },
  },
  'admin-operations': {
    titleKey: 'settings.admin.operations.title',
    descriptionKey: 'settings.admin.operations.description',
    keywordsKey: `${KEYWORDS_PREFIX}.admin-operations`,
    group: 'system',
    gate: { kind: 'superuser' },
  },
  'debug-settings': {
    titleKey: 'settings.admin.debug.title',
    descriptionKey: 'settings.admin.debug.subtitle',
    keywordsKey: `${KEYWORDS_PREFIX}.debug-settings`,
    group: 'system',
    gate: { kind: 'superuser' },
  },
};

/**
 * What the page knows about this user and this instance.
 *
 * Flattened on purpose: every field is a resolved boolean, so this module never
 * has to know which endpoint it came from, and a test can state a situation
 * without mocking a hook. All three default to the RESTRICTIVE value while
 * their request is in flight, which mirrors the components — and the index
 * rebuilds by itself once they land.
 */
export interface SettingsSearchAvailability {
  isSuperuser: boolean;
  /** `/config` → the open loops' EFFECTIVE state (the operator's switch included). */
  openLoopsEnabled: boolean;
  /** `/config` → the habits' deployment flag: what was learned is a record (ADR-214). */
  habitsEnabled: boolean;
  /** `/config` → the weather alerts' deployment flag: their rules and history are a record. */
  weatherAlertsEnabled: boolean;
  /** `/config` → the inbox analysis' deployment flag: the person's switches are a record. */
  mailAnalysisEnabled: boolean;
  /** `/config` → the connections' EFFECTIVE state (peers program). */
  peersEnabled: boolean;
  /** `/config` → the sandbox egress deployment flag: the grants are a record (ADR-298). */
  sandboxEgressEnabled: boolean;
  /** `/config` → the browser is mounted: the sign-ins kept per site are a record (ADR-403). */
  browserEnabled: boolean;
  /** `/config` → the live mode's EFFECTIVE state (ADR-299). */
  liveEnabled: boolean;
  /** `/config` → the avatar's EFFECTIVE state. */
  avatarEnabled?: boolean;
  /** `/config` → the radio capability's EFFECTIVE state (ADR-324). */
  radioEnabled: boolean;
  /** `/config` → the Media section's deployment flag: the choices are a record (ADR-280). */
  mediaEnabled: boolean;
  /** `/config` → the feed's EFFECTIVE state: its routes refuse under the switch (ADR-422). */
  feedEnabled: boolean;
  /** News records stay mounted under both deployment and operator switches. */
  newsEnabled: boolean;
  /** `/config` → the channels' EFFECTIVE state: their router refuses under the switch. */
  channelsEnabled: boolean;
  /** `/config` → external access's deployment flag: its keys are a record (ADR-280). */
  externalAccessEnabled: boolean;
  /** `/config` → Audio Direct's deployment predicate: its keys are a record (ADR-280). */
  externalAudioAccessEnabled: boolean;
  /** `/config` → the psyche's EFFECTIVE state, from the capability map alone. */
  psycheEnabled: boolean;
  /** `/config` → the journals' EFFECTIVE state. */
  journalsEnabled: boolean;
  /** `/config` → the skills' EFFECTIVE state: the account's section and the system one. */
  skillsEnabled: boolean;
  /** `/config` → the personal MCP servers' EFFECTIVE state, from the capability map alone. */
  mcpEnabled: boolean;
  /** `/config` → the knowledge spaces' EFFECTIVE state: the account's section and the system one. */
  ragSpacesEnabled: boolean;
  /** `/config` → image generation's EFFECTIVE state, from the capability map alone. */
  imageGenerationEnabled: boolean;
  /** `/config` → telephony's EFFECTIVE state, from the capability map alone. */
  telephonyEnabled: boolean;
  /** `/config` → the deployment has autonomous accounts: what they did is a record (ADR-280). */
  residentEnabled: boolean;
  /** `useHapticsSupported()` → whether this DEVICE can vibrate at all. */
  hapticsSupported: boolean;
  /** `useDebugPanelEnabled()` → `userAccessAvailable`. */
  debugUserAccess: boolean;
  /** `useLivedIn()` → a model lives in this account. */
  livedIn: boolean;
}

/** One indexed section, with its translated text pre-normalized for matching. */
export interface SettingsSearchEntry {
  token: SettingsSectionToken;
  target: SettingsSectionTarget;
  group: SettingsGroupKey;
  /** Translated section title, as displayed. */
  title: string;
  /** Translated section description, as displayed. */
  description: string;
  /** Normalized title, matched first. */
  normalizedTitle: string;
  /** Normalized keywords and group label, matched second. */
  normalizedKeywords: string;
  /** Normalized description, matched last. */
  normalizedDescription: string;
}

/** A hit, richest match first. */
export interface SettingsSearchResult extends SettingsSearchEntry {
  /**
   * Where the query was found. `title` lets the caller skip the description
   * line, which would otherwise repeat what the reader already sees.
   */
  matchedIn: 'title' | 'keywords' | 'description';
  /** Higher is a better match; see {@link MATCH_SCORE}. */
  score: number;
}

/**
 * Match tiers.
 *
 * A title that STARTS with the query outranks one that merely contains it:
 * typing "not" should put "Notifications push" above a section whose
 * description happens to mention a notification.
 */
const MATCH_SCORE = {
  titlePrefix: 5,
  title: 4,
  keywords: 3,
  description: 2,
  /** Every query word found somewhere, but not as one phrase. */
  allWords: 1,
} as const;

/** Minimal shape of the i18n `t` — keeps this module free of react-i18next. */
export type SettingsTranslate = (key: string) => string;

/**
 * Whether a section can be on the page at all for this user and instance.
 *
 * `runtime` gates answer true: they are undecidable from here, and dropping
 * them would turn "the section is empty today" into "the setting does not
 * exist", which is the worse of the two lies. One that names a capability
 * follows it: a router closed by the operator is no guess.
 *
 * @param gate - The section's declared gate.
 * @param availability - Resolved flags for this user and instance.
 * @returns False only when the section is provably absent.
 */
export function isSectionAvailable(
  gate: SettingsSectionGate,
  availability: SettingsSearchAvailability
): boolean {
  switch (gate.kind) {
    case 'instanceFlag':
      return availability[gate.flag] ?? false;
    case 'userDebugPanel':
      // The page renders `UserDebugSettings` in the non-superuser layout only;
      // a superuser gets the richer admin debug section in another tab.
      return availability.debugUserAccess && !availability.isSuperuser;
    case 'livedIn':
      return availability.livedIn;
    case 'deviceHaptics':
      return availability.hapticsSupported;
    case 'superuser':
      // The whole administration tab exists for superusers only; a section of
      // one capability also needs the instance to offer it.
      return (
        availability.isSuperuser && (gate.flag === undefined || (availability[gate.flag] ?? false))
      );
    case 'runtime':
      return gate.flag === undefined || (availability[gate.flag] ?? false);
    case 'always':
      return true;
  }
}

/**
 * Build the searchable index in the active language.
 *
 * Called from a `useMemo` keyed on `t` and the availability flags: react-i18next
 * hands back a new `t` when the language or the resources change, so a language
 * switch rebuilds the index rather than leaving it in the previous language.
 *
 * @param t - Translator for the active language.
 * @param availability - Resolved flags for this user and instance.
 * @returns Available sections, in page order.
 */
export function buildSettingsSearchIndex(
  t: SettingsTranslate,
  availability: SettingsSearchAvailability
): SettingsSearchEntry[] {
  const entries: SettingsSearchEntry[] = [];

  // `SETTINGS_SECTIONS` is iterated, not `SETTINGS_SEARCH_META`: page order is
  // declared there and it is what breaks score ties.
  for (const [token, target] of Object.entries(SETTINGS_SECTIONS) as Array<
    [SettingsSectionToken, SettingsSectionTarget]
  >) {
    const meta = SETTINGS_SEARCH_META[token];
    if (!isSectionAvailable(meta.gate, availability)) continue;

    const title = t(meta.titleKey);
    const description = t(meta.descriptionKey);
    // The group heading joins the keyword tier: "Security" is the only word
    // shared by the three security sections, and none of their titles or
    // descriptions contains it.
    const keywords = `${t(meta.keywordsKey)}, ${t(`settings.groups.${meta.group}`)}`;

    entries.push({
      token,
      target,
      group: meta.group,
      title,
      description,
      normalizedTitle: normalizeSearchText(title),
      normalizedKeywords: normalizeSearchText(keywords),
      normalizedDescription: normalizeSearchText(description),
    });
  }

  return entries;
}

/**
 * Score one entry against an already-normalized query.
 *
 * @returns The tier and its score, or null when nothing matched.
 */
function scoreEntry(
  entry: SettingsSearchEntry,
  normalizedQuery: string,
  words: string[]
): Pick<SettingsSearchResult, 'matchedIn' | 'score'> | null {
  if (entry.normalizedTitle.startsWith(normalizedQuery)) {
    return { matchedIn: 'title', score: MATCH_SCORE.titlePrefix };
  }
  if (entry.normalizedTitle.includes(normalizedQuery)) {
    return { matchedIn: 'title', score: MATCH_SCORE.title };
  }
  if (entry.normalizedKeywords.includes(normalizedQuery)) {
    return { matchedIn: 'keywords', score: MATCH_SCORE.keywords };
  }
  if (entry.normalizedDescription.includes(normalizedQuery)) {
    return { matchedIn: 'description', score: MATCH_SCORE.description };
  }
  // Last resort: the words are all there but not in that order. "notification
  // push" must find "Notifications push"; requiring the exact phrase would make
  // word order a hidden syntax rule.
  if (words.length > 1) {
    const haystack = `${entry.normalizedTitle} ${entry.normalizedKeywords} ${entry.normalizedDescription}`;
    if (words.every(word => haystack.includes(word))) {
      return { matchedIn: 'description', score: MATCH_SCORE.allWords };
    }
  }
  return null;
}

/**
 * Sections matching a raw query, best match first.
 *
 * Never truncated: a silently capped list reads as "nothing else matches". The
 * caller scrolls its listbox instead.
 *
 * @param index - Output of {@link buildSettingsSearchIndex}.
 * @param query - Raw user input; blank input yields no results.
 * @returns Matches sorted by score, ties broken by page order.
 */
export function matchSettingsSections(
  index: readonly SettingsSearchEntry[],
  query: string
): SettingsSearchResult[] {
  const normalizedQuery = normalizeSearchText(query.trim());
  if (!normalizedQuery) return [];

  const words = normalizedQuery.split(/\s+/).filter(Boolean);
  const results: SettingsSearchResult[] = [];

  for (const entry of index) {
    const hit = scoreEntry(entry, normalizedQuery, words);
    if (hit) results.push({ ...entry, ...hit });
  }

  // `sort` is stable in every engine the app targets, so equal scores keep the
  // page order `index` arrived in.
  return results.sort((left, right) => right.score - left.score);
}
