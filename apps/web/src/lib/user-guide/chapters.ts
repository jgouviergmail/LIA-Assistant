/**
 * The user guide's structure: its themes, and what each one is about.
 *
 * This is the one place that says which screens, settings and help sections a
 * chapter covers. Everything a reader could find out of date is read from the
 * application's own tables instead of being written here: a label, a path, an
 * icon, whether this instance offers the thing at all.
 *
 * - A reference that leads nowhere does not compile: pages are the header's
 *   segments, settings the deep-link tokens, help sections the FAQ registry.
 * - A new page, a new setting or a new help section must enter a chapter, or
 *   `GUIDE_LEFT_OUT` with its reason (`__tests__/coverage.guard.test.ts`).
 *
 * The words live apart, one file per language (`src/data/user-guide/text/`),
 * and the pictures in `visuals.ts`. How to add or change a chapter:
 * `docs/technical/USER_GUIDE.md`.
 */

import type { FaqSection } from '@/components/faq/faq-sections';
import type { DashboardDestination } from '@/lib/dashboard-nav';
import { SETTINGS_SECTIONS, type SettingsSectionToken } from '@/lib/settings-sections';

/** A page of the application, named by its segment in the header's table. */
export type GuidePage = DashboardDestination['segment'];

/** The families the chapters are gathered in, in reading order. */
export const GUIDE_GROUPS = ['daily', 'create', 'everywhere', 'yours'] as const;

export type GuideGroupId = (typeof GUIDE_GROUPS)[number];

export interface GuideChapterDefinition {
  group: GuideGroupId;
  /** The pages the chapter teaches, the one to open first in front. */
  pages: readonly GuidePage[];
  /** Settings without which the theme does not work, in the order to do them. */
  requires: readonly SettingsSectionToken[];
  /** Settings that refine it, the most useful first. */
  refines: readonly SettingsSectionToken[];
  /** The help sections that answer the questions left. */
  faq: readonly FaqSection[];
}

/** The chapters, in reading order. */
export const GUIDE_CHAPTERS = {
  // ---- Day to day
  chat: {
    group: 'daily',
    pages: ['chat'],
    requires: [],
    refines: ['usage-preferences', 'display-mode', 'chat-shortcuts'],
    faq: ['getting_started', 'chat', 'computed', 'sub_agents'],
  },
  day: {
    group: 'daily',
    pages: ['', 'feed'],
    requires: ['briefing-grid'],
    refines: ['feed'],
    faq: ['today', 'feed'],
  },
  mail: {
    group: 'daily',
    pages: ['tools'],
    requires: ['connectors'],
    refines: ['mail-analysis', 'writing-style'],
    faq: ['tool_examples_services', 'connectors', 'workbench'],
  },
  planning: {
    group: 'daily',
    pages: ['tools'],
    requires: ['connectors', 'timezone'],
    refines: ['reminders'],
    faq: ['rappels', 'tool_examples_services', 'workbench'],
  },
  people: {
    group: 'daily',
    pages: ['relations'],
    requires: ['connectors'],
    refines: ['open-loops'],
    faq: ['relations'],
  },
  outside: {
    group: 'daily',
    pages: ['weather', 'news', 'media'],
    requires: ['location'],
    refines: ['weather-alerts', 'news', 'media'],
    faq: ['weather', 'news', 'media', 'tool_examples_external'],
  },

  // ---- Create and work
  documents: {
    group: 'create',
    pages: ['spaces'],
    requires: [],
    refines: ['generated-assets', 'connectors'],
    faq: ['rag_spaces', 'files'],
  },
  create: {
    group: 'create',
    pages: ['writing'],
    requires: [],
    refines: ['image-generation', 'documents', 'generated-assets'],
    faq: ['writing', 'image_generation', 'document_generation', 'interactive_pages'],
  },
  meetings: {
    group: 'create',
    pages: ['meetings'],
    requires: [],
    refines: ['meetings'],
    faq: ['meetings'],
  },
  workboard: {
    group: 'create',
    pages: ['workboard'],
    requires: [],
    refines: [],
    faq: ['workboard'],
  },
  practice: {
    group: 'create',
    pages: ['focus', 'theatre', 'language', 'health'],
    requires: [],
    refines: ['health-metrics'],
    faq: ['focus', 'theatre', 'language_quarter', 'health_metrics'],
  },

  // ---- LIA everywhere
  voice: {
    group: 'everywhere',
    pages: ['chat'],
    requires: ['voice-mode'],
    refines: ['live-mode', 'avatar', 'radio'],
    faq: ['voice_mode', 'radio'],
  },
  proactive: {
    group: 'everywhere',
    pages: ['notifications'],
    requires: ['notifications', 'heartbeat'],
    refines: ['proactive-discussions', 'interests', 'habits'],
    faq: ['heartbeat', 'interests', 'habits'],
  },
  routines: {
    group: 'everywhere',
    pages: [],
    requires: ['scheduled-actions'],
    refines: ['timezone', 'act-authorizations'],
    faq: ['scheduled_actions'],
  },
  devices: {
    group: 'everywhere',
    pages: ['sms'],
    requires: ['notifications'],
    refines: [
      'channels',
      'sms',
      'telephony-identity',
      'telephony-calls',
      'external-access',
      'external-audio-access',
    ],
    faq: ['telegram', 'lia_mailbox', 'telephony', 'external_access'],
  },
  together: {
    group: 'everywhere',
    pages: ['world'],
    requires: ['peer-connections'],
    refines: [],
    faq: ['peers', 'world'],
  },
  extend: {
    group: 'everywhere',
    pages: [],
    requires: ['skills'],
    refines: ['plugins', 'admin-mcp-servers', 'mcp-servers', 'sandbox-egress'],
    faq: ['skills', 'plugins', 'mcp_servers'],
  },

  // ---- Yours
  look: {
    group: 'yours',
    pages: ['settings'],
    requires: ['language'],
    refines: [
      'personality',
      'eyes-style',
      'theme',
      'font',
      'font-size',
      'my-shortcuts',
      'psyche',
      'haptics',
    ],
    faq: ['settings', 'psyche'],
  },
  memory: {
    group: 'yours',
    pages: [],
    requires: ['memories'],
    refines: ['journals', 'writing-style'],
    faq: ['journals'],
  },
  trust: {
    group: 'yours',
    pages: [],
    requires: ['security-auth'],
    refines: [
      'act-authorizations',
      'security-devices',
      'vault',
      'browser-sign-ins',
      'user-consumption-export',
      'security-export',
    ],
    faq: ['privacy', 'registers', 'usage_limits', 'other'],
  },
} as const satisfies Readonly<Record<string, GuideChapterDefinition>>;

export type GuideChapterId = keyof typeof GUIDE_CHAPTERS;

/** Every chapter, in reading order. */
export const GUIDE_CHAPTER_IDS = Object.keys(GUIDE_CHAPTERS) as readonly GuideChapterId[];

/** The chapter's definition, its lists read as the wide types they satisfy. */
export function guideChapter(id: GuideChapterId): GuideChapterDefinition {
  return GUIDE_CHAPTERS[id];
}

/**
 * Narrow a URL segment to a chapter.
 *
 * @param value - The `[chapter]` segment of the route.
 * @returns True when the guide holds that chapter.
 */
export function isGuideChapterId(value: string): value is GuideChapterId {
  return Object.hasOwn(GUIDE_CHAPTERS, value);
}

/** A step of the way in: where it is done, and the chapter that says more. */
export type GuideFirstStepDefinition = { chapter: GuideChapterId } & (
  { page: GuidePage; setting?: never } | { setting: SettingsSectionToken; page?: never }
);

/** The first steps, in the order a new account should take them. */
export const GUIDE_FIRST_STEPS = {
  hello: { page: 'chat', chapter: 'chat' },
  accounts: { setting: 'connectors', chapter: 'mail' },
  place: { setting: 'location', chapter: 'outside' },
  style: { setting: 'personality', chapter: 'look' },
  notifications: { setting: 'notifications', chapter: 'proactive' },
  home: { setting: 'briefing-grid', chapter: 'day' },
  security: { setting: 'security-auth', chapter: 'trust' },
} as const satisfies Readonly<Record<string, GuideFirstStepDefinition>>;

export type GuideFirstStepId = keyof typeof GUIDE_FIRST_STEPS;

export const GUIDE_FIRST_STEP_IDS = Object.keys(GUIDE_FIRST_STEPS) as readonly GuideFirstStepId[];

/**
 * What the guide leaves out on purpose, each with its reason.
 *
 * The administration tab is left out as a whole (`isAdministrationSetting`): the
 * guide is for the people who use LIA, and the help page answers the rest.
 */
export const GUIDE_LEFT_OUT: {
  readonly pages: Readonly<Partial<Record<GuidePage, string>>>;
  readonly settings: Readonly<Partial<Record<SettingsSectionToken, string>>>;
  readonly faq: Readonly<Partial<Record<FaqSection, string>>>;
} = {
  pages: {
    faq: 'the page the guide is opened from',
  },
  settings: {
    'debug-panel': 'a diagnostic panel an administrator grants, not a way to use LIA',
    'resident-notebook': 'offered only to an account a model lives in, which no person uses',
  },
  faq: {
    administration: 'for the person who runs the instance, who has the administration tab',
    self_hosting: 'for the person who installs LIA, before there is an account to guide',
  },
};

/** Whether a setting belongs to the administration tab, which the guide does not teach. */
export function isAdministrationSetting(token: SettingsSectionToken): boolean {
  return SETTINGS_SECTIONS[token].tab === 'administration';
}
