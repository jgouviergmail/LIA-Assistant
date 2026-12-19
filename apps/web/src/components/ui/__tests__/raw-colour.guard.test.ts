/**
 * Raw-colour guard — the chrome follows the theme; only an identity keeps its own hue.
 *
 * The owner, 2026-11-24: colours outside the theme go. Measured that day, 766 raw Tailwind
 * palette classes (`text-red-600`, `bg-gray-50`, `border-indigo-400`…) sat in 90 files of
 * the authenticated application: buttons, notices, errors and badges drawn in fixed hues
 * that ignored the person's accent and the OLED dark, some with no dark variant at all. A
 * state now says itself with the status tokens (`success`, `warning`, `destructive`), the
 * chrome with the neutral ones and the accent (`primary`).
 *
 * What may keep a raw hue is an IDENTITY, declared below with its reason: a colour that IS
 * the thing (a person's avatar, the nine fixed tones of the home cards, the psyche's moods,
 * a connector's brand, the token meter paired with its emoji discs, a graduated gauge, the
 * weather's data, an illustration, the search highlighter, a favourite's gold star). Each
 * declared file also states how many distinct raw classes it holds; that number may only
 * go down, and a file left with none must leave the list.
 *
 * What is read: every string the code holds (literals and template parts, through
 * TypeScript's parser), never a comment. Scope: the authenticated application; the public
 * site, the guides, the debug instrument and the World keep their own identities.
 */

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

/** The other identities, by their place in `src/`. */
const OUT_OF_SCOPE: readonly RegExp[] = [
  /^components\/(landing|showroom|blog|changelog|guides|debug)\//,
  /^components\/faq\/PublicFAQContent\.tsx$/,
  /^features\/world\//,
  /^app\/\[lng\]\/(?!dashboard\/)/,
];

const AVATAR = 'a person’s or the assistant’s avatar wears its own colour, the same in every theme';
const HOME_TONE =
  'the home cards wear the fixed domain tones of the display cards (design system: card colour is fixed)';
const DATA = 'the colours ARE the data (temperature, sky, health readings), drawn as a chart';
const METER = 'the token meter pairs each figure with its emoji disc (🟠 IN, 🟢 OUT, 🔵 CACHE, 🟣)';
const GAUGE = 'a graduated gauge of four or five steps, which three status tokens cannot draw';
const ONBOARDING = 'the onboarding’s illustrations';
const STAR = 'a favourite’s star is gold, as everywhere it is drawn';

/** File → its reason and how many distinct raw classes it holds (shrink-only). */
const DECLARED: Readonly<Record<string, { reason: string; max: number }>> = {
  'lib/feed/grounds.ts': {
    reason:
      'the feed card grounds the person chooses for each kind (owner, 2026-12-14): six fixed light tints, the same in every theme',
    max: 18,
  },
  'components/chat/ChatMessage.tsx': { reason: METER, max: 5 },
  'components/chat/ContextUsagePill.tsx': { reason: `${GAUGE}; ${METER}`, max: 12 },
  'components/live/LiveMeter.tsx': { reason: METER, max: 2 },
  'components/usage/UsageGauge.tsx': { reason: GAUGE, max: 4 },
  'hooks/useInterests.ts': { reason: GAUGE, max: 5 },
  'components/chat/search/ChatSearchBar.tsx': {
    reason: 'the search highlighter’s amber, the one `.lia-search-mark` paints on every match',
    max: 6,
  },
  'components/dashboard/cards/AgendaCard.tsx': { reason: HOME_TONE, max: 3 },
  'components/dashboard/cards/BirthdaysCard.tsx': { reason: HOME_TONE, max: 2 },
  'components/dashboard/cards/DocumentsCard.tsx': { reason: HOME_TONE, max: 2 },
  'components/dashboard/cards/ForYouCard.tsx': { reason: HOME_TONE, max: 4 },
  'components/dashboard/cards/HealthCard.tsx': { reason: HOME_TONE, max: 2 },
  'components/dashboard/cards/HealthDial.tsx': { reason: DATA, max: 12 },
  'components/dashboard/cards/MailsCard.tsx': { reason: HOME_TONE, max: 2 },
  'components/dashboard/cards/RemindersCard.tsx': { reason: HOME_TONE, max: 2 },
  'components/dashboard/cards/SmsCard.tsx': { reason: HOME_TONE, max: 2 },
  'components/dashboard/cards/TasksCard.tsx': { reason: HOME_TONE, max: 4 },
  'components/dashboard/cards/WeatherCard.tsx': { reason: HOME_TONE, max: 4 },
  'components/dashboard/cards/WeatherHourlyChart.tsx': { reason: DATA, max: 4 },
  'components/dashboard/cards/WeatherIllustration.tsx': { reason: DATA, max: 10 },
  'components/dashboard/cards/WorkboardCard.tsx': { reason: HOME_TONE, max: 2 },
  'lib/domain-tone.ts': { reason: 'the table of the nine fixed domain tones itself', max: 60 },
  'components/weather/DayWeather.tsx': { reason: DATA, max: 2 },
  'components/weather/WeatherPageDays.tsx': { reason: DATA, max: 3 },
  'components/weather/WeatherPageEphemeris.tsx': { reason: DATA, max: 4 },
  'components/weather/WeatherPageHero.tsx': { reason: DATA, max: 8 },
  'components/weather/WeatherPageHourly.tsx': { reason: DATA, max: 8 },
  'components/onboarding/OnboardingIllustration.tsx': { reason: ONBOARDING, max: 51 },
  'components/onboarding/pages/Page1Welcome.tsx': { reason: ONBOARDING, max: 12 },
  'components/onboarding/pages/Page2Connectors.tsx': { reason: ONBOARDING, max: 6 },
  'components/onboarding/pages/Page4Memory.tsx': { reason: ONBOARDING, max: 13 },
  'components/onboarding/pages/Page5Interests.tsx': { reason: ONBOARDING, max: 14 },
  'components/onboarding/pages/Page7Examples.tsx': { reason: ONBOARDING, max: 30 },
  'components/psyche/AssistantAvatar.tsx': { reason: AVATAR, max: 25 },
  'components/relations/RelationAvatar.tsx': { reason: AVATAR, max: 21 },
  'lib/psyche-colors.ts': { reason: 'the psyche’s moods, each its own hue', max: 66 },
  'components/psyche/PsycheEducation.tsx': {
    reason: 'the psyche’s moods, each its own hue',
    max: 11,
  },
  'components/settings/connectors/constants.ts': {
    reason: 'a connector’s icon wears its service’s brand colour',
    max: 20,
  },
  'components/ui/skill-badge.tsx': {
    reason: 'the chat’s skill badge, a documented deviation of the design system (cyan)',
    max: 4,
  },
  'components/relations/RelationCardList.tsx': { reason: STAR, max: 2 },
  'components/relations/RelationDetailPanel.tsx': { reason: STAR, max: 2 },
  'components/settings/AdminPersonalitiesSection.tsx': { reason: STAR, max: 2 },
  'components/spaces/SpaceCard.tsx': { reason: STAR, max: 2 },
  'components/media/TvChannelCard.tsx': { reason: STAR, max: 2 },
};

/** A raw palette class, with or without its variants: `text-red-600`, `dark:bg-gray-900/40`. */
const RAW =
  /(?<![\w-])(?:[a-z0-9[\]&_=:-]*:)?(?:bg|text|border|ring|fill|stroke|from|to|via|decoration|outline|divide|placeholder|shadow|accent|caret)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}(?:\/\d{1,3})?(?![\w-])/g;

/**
 * The distinct raw palette classes a source names in its code strings, never its comments.
 *
 * @param name - The file's name (its extension says whether it holds JSX).
 * @param text - Its source.
 * @returns The classes, sorted.
 */
export function rawColours(name: string, text: string): string[] {
  const kind = name.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const source = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, kind);
  const found = new Set<string>();
  const add = (value: string) => value.match(RAW)?.forEach(token => found.add(token));
  const visit = (node: ts.Node): void => {
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      add(node.text);
      return;
    }
    if (ts.isTemplateExpression(node)) {
      add(node.head.text);
      node.templateSpans.forEach(span => add(span.literal.text));
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return [...found].sort();
}

const SOURCES = readSources(
  file =>
    (file.relative.endsWith('.tsx') || file.relative.endsWith('.ts')) &&
    !file.isTest &&
    !file.relative.includes('.test.') &&
    !OUT_OF_SCOPE.some(scope => scope.test(file.relative))
);
const FOUND = new Map(
  SOURCES.map(({ relative, text }) => [relative, rawColours(relative, text)] as const).filter(
    ([, colours]) => colours.length > 0
  )
);

describe('raw-colour guard', () => {
  it('reads the application', () => {
    // A scope that matched nothing would make the guard pass vacuously.
    expect(SOURCES.length).toBeGreaterThan(800);
  });

  it('finds a raw class in every shape it takes, never in a comment', () => {
    const sample = [
      "const a = 'text-red-600 dark:text-red-400 hover:bg-gray-50';",
      '// bg-amber-100 was the old ground',
      'const b = `border-indigo-300/50 ${tone} text-warning bg-primary/10`;',
    ].join('\n');
    expect(rawColours('sample.ts', sample)).toEqual([
      'border-indigo-300/50',
      'dark:text-red-400',
      'hover:bg-gray-50',
      'text-red-600',
    ]);
  });

  it('keeps raw hues to the identities declared, no more of them than declared', () => {
    const refused = [...FOUND].flatMap(([file, colours]) => {
      const declared = DECLARED[file];
      if (!declared) return [`${file}: ${colours.join(' ')}`];
      return colours.length > declared.max ? [`${file}: ${colours.length} > ${declared.max}`] : [];
    });
    expect(
      refused,
      'draw a state with `success`/`warning`/`destructive`, the chrome with the neutral tokens and `primary`; declare an identity here with its reason'
    ).toEqual([]);
  });

  it('declares nothing that no longer holds a raw hue, nor more than it holds', () => {
    const stale = Object.entries(DECLARED).flatMap(([file, { max }]) => {
      const held = FOUND.get(file)?.length ?? 0;
      return held === max ? [] : [`${file}: declared ${max}, holds ${held}`];
    });
    expect(stale, 'lower the number (or remove the entry) when a file loses raw hues').toEqual([]);
  });
});
