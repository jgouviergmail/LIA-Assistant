/**
 * The home page's pitch as language-neutral data: who is compared, on which
 * criteria and with which status. Every word lives in the locales. The browser
 * imports this module through the comparison explorer, so it names the
 * comparison's keys alone: the positioning and the arguments are rendered on
 * the server, and their subtrees never reach the browser
 * (`i18n/scoped-translations.ts`).
 *
 * LIA always faces ONE contender at a time: a four-column table was
 * unreadable (owner, 2026-11-15).
 *
 * A competitor statement is a claim about someone else's product: each one was
 * read in that product's own documentation and official announcements
 * on `COMPARISON_SOURCES_READ_ON`, and the page says
 * so under the table (docs/technical/LANDING_PAGE.md). A status is changed with
 * its sentences, in the six locales, never alone.
 */

import { LOCALE_MAP, type Language } from '@/i18n/settings';
import { LIA_MARK_SRC } from '@/lib/brand';

export const CONTENDER_IDS = ['lia', 'openclaw', 'hermes', 'muse', 'dots', 'duet'] as const;
export type ContenderId = (typeof CONTENDER_IDS)[number];
export type CompetitorId = Exclude<ContenderId, 'lia'>;
export const COMPETITOR_IDS: readonly CompetitorId[] = [
  'openclaw',
  'hermes',
  'muse',
  'dots',
  'duet',
];

/** Proper names: the same in every language. */
export const CONTENDER_NAMES: Readonly<Record<ContenderId, string>> = {
  lia: 'LIA',
  openclaw: 'OpenClaw',
  hermes: 'Hermes Agent',
  muse: 'Meta Muse',
  dots: 'OpenAI dots',
  duet: 'Claude Duet',
};

/**
 * Each product's own mark, served from this application (`public/`), never
 * fetched from a vendor. The third-party files are the icons their publishers
 * serve on their own websites: read on 2026-11-15, openclaw.ai `/favicon.svg`
 * and muse.ai `/images/favicon/app-squiggle.svg` copied unchanged, the Hermes
 * Agent documentation's `/docs/img/logo.png` downscaled to 128 px; read on
 * 2026-12-13, claude.com `/static/duet/app-icon.svg` (Claude Duet's own app
 * icon) copied unchanged, and openai.com `/favicon.svg` for dots — the product
 * has no icon of its own, it lives in ChatGPT — with its dark-scheme rule
 * removed so the chip shows it as drawn for a light ground. Trademarks of their
 * owners (NOTICE.md).
 */
export const CONTENDER_MARKS: Readonly<Record<ContenderId, string>> = {
  lia: LIA_MARK_SRC,
  openclaw: '/comparison-icons/openclaw.svg',
  hermes: '/comparison-icons/hermes-agent.png',
  muse: '/comparison-icons/meta-muse.svg',
  dots: '/comparison-icons/openai-dots.svg',
  duet: '/comparison-icons/claude-duet.svg',
};

/**
 * The duel buttons' names, short enough for a third of a 320 px phone's row:
 * the five tiles stand three then two there (`ComparisonExplorer`).
 */
export const CONTENDER_SHORT_NAMES: Readonly<Record<CompetitorId, string>> = {
  openclaw: 'OpenClaw',
  hermes: 'Hermes',
  muse: 'Muse',
  dots: 'dots',
  duet: 'Duet',
};

/** LIA's cells say a little more: three lines against two. */
export const BULLETS_PER_CONTENDER: Readonly<Record<ContenderId, number>> = {
  lia: 3,
  openclaw: 2,
  hermes: 2,
  muse: 2,
  dots: 2,
  duet: 2,
};

export type ComparisonStatus = 'yes' | 'mid' | 'no';

export const CRITERION_IDS = ['agentic', 'daily', 'family', 'voice', 'memory', 'admin'] as const;
export type CriterionId = (typeof CRITERION_IDS)[number];

export interface Criterion {
  id: CriterionId;
  status: Readonly<Record<ContenderId, ComparisonStatus>>;
}

export const CRITERIA: readonly Criterion[] = [
  {
    id: 'agentic',
    status: { lia: 'yes', openclaw: 'yes', hermes: 'yes', muse: 'yes', dots: 'yes', duet: 'yes' },
  },
  {
    id: 'daily',
    status: { lia: 'yes', openclaw: 'mid', hermes: 'mid', muse: 'mid', dots: 'mid', duet: 'mid' },
  },
  {
    id: 'family',
    status: { lia: 'yes', openclaw: 'mid', hermes: 'mid', muse: 'no', dots: 'no', duet: 'no' },
  },
  {
    id: 'voice',
    status: { lia: 'yes', openclaw: 'yes', hermes: 'yes', muse: 'mid', dots: 'mid', duet: 'mid' },
  },
  {
    id: 'memory',
    status: { lia: 'yes', openclaw: 'mid', hermes: 'mid', muse: 'mid', dots: 'mid', duet: 'mid' },
  },
  {
    id: 'admin',
    status: { lia: 'yes', openclaw: 'mid', hermes: 'mid', muse: 'no', dots: 'mid', duet: 'mid' },
  },
];

/** The five argument tiles, in reading order. */
export const ARGUMENT_IDS = ['agentic', 'manual', 'family', 'voice', 'governance'] as const;
export type ArgumentId = (typeof ARGUMENT_IDS)[number];

/** The day the competitors' statements were read, shown under the table. */
export const COMPARISON_SOURCES_READ_ON = '2026-12-13';

/**
 * A reading day in the page's language — the comparison's by default, or another
 * table's (the home page's duel). A calendar day, not an instant: read in UTC so
 * no zone moves it. Formatted ONCE, by the server section, so the
 * browser never re-formats it with ICU data of its own.
 */
export function formatSourcesReadOn(
  lng: Language,
  day: string = COMPARISON_SOURCES_READ_ON
): string {
  return new Intl.DateTimeFormat(LOCALE_MAP[lng], { dateStyle: 'long', timeZone: 'UTC' }).format(
    new Date(`${day}T00:00:00Z`)
  );
}

export const COMPARISON_SOURCES = [
  { key: 'openclaw', href: 'https://docs.openclaw.ai/' },
  { key: 'openclaw_multiplayer', href: 'https://docs.openclaw.ai/start/multiplayer' },
  { key: 'hermes', href: 'https://hermesagent.com/docs' },
  {
    key: 'muse_announcement',
    href: 'https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/',
  },
  {
    key: 'muse_spaces',
    href: 'https://about.fb.com/news/2026/11/introducing-spaces-customize-muse-app/',
  },
  {
    key: 'muse_voice',
    href: 'https://about.fb.com/news/2026/11/introducing-muse-ai-voice-expressive-avatars/',
  },
  {
    key: 'muse_design',
    href: 'https://muse.ai/blog/how-we-designed-muse',
  },
  {
    key: 'muse_calls',
    href: 'https://www.meta.com/help/superintelligence/1355022073359111/',
  },
  {
    key: 'muse_confidential',
    href: 'https://www.meta.com/help/superintelligence/947796291517569/',
  },
  { key: 'dots_announcement', href: 'https://openai.com/index/introducing-dots/' },
  {
    key: 'dots_help',
    href: 'https://help.openai.com/en/articles/20001530-getting-started-with-your-dot',
  },
  { key: 'duet_announcement', href: 'https://claude.com/product/claude-duet' },
  {
    key: 'duet_help',
    href: 'https://support.claude.com/en/articles/17631495-get-started-with-claude-duet',
  },
] as const;

/** Where a reader reports a statement that went stale. */
export const COMPARISON_REPORT_URL = 'https://github.com/jgouviergmail/LIA-Assistant/issues';

const COMPARISON = 'landing.comparison';

/** One cell's keys: a head line, its bullets, its punchline. */
export function cellKeys(
  criterion: CriterionId,
  contender: ContenderId
): { head: string; bullets: string[]; punch: string } {
  const base = `${COMPARISON}.rows.${criterion}.${contender}`;
  return {
    head: `${base}.head`,
    bullets: Array.from(
      { length: BULLETS_PER_CONTENDER[contender] },
      (_, index) => `${base}.b${index + 1}`
    ),
    punch: `${base}.punch`,
  };
}
