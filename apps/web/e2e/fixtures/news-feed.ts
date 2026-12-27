/**
 * A feed as a person meets it: several sources, hours through a day, some articles pictured
 * and some not, one read, one corrected, one an excerpt — and what LIA wrote from it.
 *
 * Every word is invented for the fixture; the pictures are drawn here (no publisher asset,
 * no external fetch).
 */
import type {
  NewsAssistView,
  NewsEvidenceArticle,
  NewsFeedAssist,
  NewsItem,
  NewsPageData,
  NewsSource,
  NewsTopic,
} from '../../src/types/news';
import type { NewsBrief } from '../../src/types/briefing';
import { assistView } from './news-assists';
import { newsSource } from './news';
import { readingRevision } from './news-reading';
import { e2eIso } from './clock';

const SOURCES = [
  ['b98e31bf-359b-4a46-8890-b0bd50f7bc47', 'Public Science'],
  ['5a0c2f7e-0d0b-4d6e-9a53-6a7a3f1d2c01', 'The Harbour Post'],
  ['c1f4a2de-7b1c-4c0a-8f2e-0e9b6d3a4b02', 'Open Economy Review'],
  ['e7d3b6a1-2c4f-4b8d-9e1a-3f5c7a9b0d03', 'City Desk'],
] as const;

export const feedSources: NewsSource[] = SOURCES.map(([id, label]) => ({
  ...newsSource,
  id,
  source_id: id,
  label,
  url: `https://${label.toLowerCase().replaceAll(' ', '-')}.example/feed`,
}));

export const feedTopic: NewsTopic = {
  id: '33333333-3333-4333-8333-333333333333',
  version: 1,
  rules: {
    enabled: true,
    label: 'Energy',
    include: ['solar', 'grid'],
    exclude: [],
    subscription_ids: [],
  },
};

/** [title, lead, source index, published (UTC), pictured] */
const ARTICLES = [
  [
    'Twelve years of measurements redraw the map of a changing coastline',
    'A research team publishes the complete series of its observations, and says what they do not establish.',
    0,
    '2026-12-01T08:30:00Z',
    true,
  ],
  [
    'The harbour ferry returns to a winter timetable on Monday',
    'Crossings start an hour later and the last boat leaves at 21:40; the operator blames maintenance on the east pier.',
    1,
    '2026-12-01T07:05:00Z',
    true,
  ],
  [
    'Central bank holds its rate and trims next year’s growth forecast',
    'The committee was unanimous. Its statement points at energy prices and a slower housing market.',
    2,
    '2026-12-01T06:45:00Z',
    false,
  ],
  [
    'A solar roof for every public school: the city publishes its plan',
    'Forty-two buildings in three years, financed by the regional grid fund and a loan voted in March.',
    3,
    '2026-11-30T17:20:00Z',
    true,
  ],
  [
    'Why the night sky looks brighter this week',
    'Three planets line up before dawn. An astronomer explains where to look, and what a phone camera can catch.',
    0,
    '2026-11-30T15:00:00Z',
    true,
  ],
  [
    'Council votes a new public library for the northern district',
    'The building opens in two years on the site of the former depot, with a reading room open until midnight.',
    3,
    '2026-11-30T00:00:00Z',
    false,
  ],
  [
    'Shipping costs fall for the fourth month in a row',
    'Rates on the main routes are back to their level of two years ago, the weekly index shows.',
    2,
    '2026-11-29T11:10:00Z',
    true,
  ],
  [
    'The old lighthouse opens to visitors after three years of works',
    'One hundred and eighty steps, a restored lens and a view over the whole bay: bookings open on Saturday.',
    1,
    '2026-11-29T09:00:00Z',
    true,
  ],
  [
    'Grid operator warns of a tight January if the cold lasts',
    'Reserves are adequate in a mild winter, its seasonal outlook says, and thin in a long cold spell.',
    2,
    '2026-11-28T18:30:00Z',
    false,
  ],
] as const;

export const feedItems: NewsItem[] = ARTICLES.map(
  ([title, preview, source, published, picture], index) => {
    const id = `7895b6ec-4975-44fd-85c3-3498${String(index).padStart(2, '0')}c5b33b`;
    return {
      id,
      has_image: picture,
      has_source: index !== 5,
      ref: { article_id: id, revision_id: readingRevision },
      subscription_id: SOURCES[source][0],
      source_label: SOURCES[source][1],
      title,
      preview,
      figures_to_check: [],
      translation: 'ready',
      published_at: published,
      first_seen_at: published,
      order_at: published,
      content_kind: index === 6 ? 'excerpt' : 'full',
      source_language: index % 3 === 0 ? 'fr' : 'en',
      is_read: index === 4,
      updated_since_read: index === 4,
      state_version: 0,
      saved_id: null,
      categories: [],
      commercial: null,
    };
  }
);

export const feedPage: NewsPageData = {
  language: 'en',
  total: 148,
  unread: 81,
  unsearchable: 0,
  untranslatable: 0,
  unlabelled: 0,
  set_aside: 0,
  by_source: Object.fromEntries(SOURCES.map(([id]) => [id, 37])),
  by_translation: { ready: 148 },
  snapshot_at: '2026-12-01T10:00:00Z',
  selection_version: 'fixture-feed',
  next_cursor: 'next-page',
  items: feedItems,
};

/** A drawn landscape, one hue per article: a picture's weight in a card without any asset. */
export function feedPicture(seed: number): string {
  const hue = (seed * 67 + 205) % 360;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" preserveAspectRatio="xMidYMid slice">
<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="hsl(${hue} 55% 62%)"/><stop offset="1" stop-color="hsl(${(hue + 40) % 360} 60% 84%)"/>
</linearGradient></defs>
<rect width="640" height="360" fill="url(#s)"/>
<circle cx="${140 + ((seed * 53) % 360)}" cy="96" r="38" fill="hsl(${(hue + 30) % 360} 90% 92%)"/>
<path d="M0 250 L120 170 L230 232 L350 140 L470 226 L560 182 L640 236 L640 360 L0 360 Z" fill="hsl(${hue} 38% 38%)"/>
<path d="M0 300 L160 236 L300 292 L460 244 L640 302 L640 360 L0 360 Z" fill="hsl(${hue} 42% 26%)"/>
</svg>`;
}

const evidence = (item: NewsItem, id: number): NewsEvidenceArticle => ({
  id,
  ref: item.ref,
  title: item.title ?? '',
  source_label: item.source_label,
  published_at: item.published_at,
  scope: 'preview',
  blocks: [{ id: 'preview', kind: 'paragraph', text: item.preview ?? '' }],
  has_image: item.has_image === true,
});
const SOURCES_READ = feedItems.map((item, index) => evidence(item, index + 1));
const quote = (article: number) => ({
  article,
  block: 'preview',
  quote: SOURCES_READ[article - 1].blocks[0].text,
});
const written = (
  action: NewsAssistView['action'],
  job: string,
  answer: Partial<NonNullable<NewsAssistView['answer']>>
): NewsAssistView => ({
  ...assistView,
  job: { ...assistView.job, job_id: job },
  action,
  // Two hours before the page opens: a reading of the day it is shown in.
  created_at: e2eIso(-2 * 3_600_000),
  covered_articles: SOURCES_READ.length,
  total_articles: 148,
  sources: SOURCES_READ,
  answer: { language: 'en', absent: false, points: [], groups: [], matches: [], ...answer },
});

/**
 * The brief's lines, in order. The second holds two sentences and rests on two articles of
 * one publisher, neither pictured; the others are one sentence on one pictured article.
 */
export const FEED_BRIEF_LINES = [
  'The city will put a solar roof on each of its forty-two schools.',
  'The grid operator warns of a tight January if the cold lasts. The central bank points at energy prices too.',
  'Shipping costs fall for a fourth month in a row.',
  'The harbour ferry moves to its winter timetable on Monday.',
  'The old lighthouse reopens to visitors after three years of works.',
] as const;
const BRIEF_QUOTES = [[4], [9, 3], [7], [2], [8]];
export const feedDigest = written('digest', '0d1c2b3a-0000-4000-8000-000000000001', {
  points: FEED_BRIEF_LINES.map((text, index) => ({
    kind: 'reported' as const,
    text,
    quotes: BRIEF_QUOTES[index].map(quote),
  })),
});

/** The brief as the home reads it: each point with the one article that illustrates it. */
export const feedBrief: NewsBrief = {
  language: 'en',
  created_at: feedDigest.created_at,
  points: (feedDigest.answer?.points ?? []).map(point => {
    const article = SOURCES_READ[point.quotes[0].article - 1];
    return { text: point.text, ref: article.ref, has_image: article.has_image === true };
  }),
};
export const feedGroups = written('group', '0d1c2b3a-0000-4000-8000-000000000002', {
  groups: [
    {
      title: 'A tight winter for the power grid',
      articles: [9, 4, 3],
      quotes: [quote(9), quote(4)],
    },
  ],
});
export const feedSubjects = written('classify', '0d1c2b3a-0000-4000-8000-000000000003', {
  matches: [
    {
      article: 4,
      subject: feedTopic.id,
      score: 0.94,
      reason: 'The plan puts solar panels on every public school and is financed by the grid fund.',
      quotes: [quote(4)],
    },
    {
      article: 9,
      subject: feedTopic.id,
      score: 0.9,
      reason:
        'The grid operator’s seasonal outlook is about the supply of electricity this winter.',
      quotes: [quote(9)],
    },
  ],
});
export const feedAssists: NewsFeedAssist[] = [
  { action: 'digest', current: feedDigest, previous: null },
  { action: 'group', current: feedGroups, previous: null },
  { action: 'classify', current: feedSubjects, previous: null },
];

/** What a comparison of the event's three articles answers. */
export const feedComparison: NewsAssistView = {
  ...written('compare', '0d1c2b3a-0000-4000-8000-000000000004', {
    points: [
      {
        kind: 'agreement',
        text: 'All three tie this winter’s outlook to energy prices and to how long the cold lasts.',
        quotes: [quote(9), quote(3)],
      },
      {
        kind: 'difference',
        text: 'The grid operator speaks of thin reserves; the city’s plan only takes effect over three years.',
        quotes: [quote(9), quote(4)],
      },
      {
        kind: 'omission',
        text: 'Only the central bank’s statement mentions the housing market.',
        quotes: [quote(3)],
      },
    ],
  }),
  covered_articles: 3,
  total_articles: 3,
  sources: [SOURCES_READ[2], SOURCES_READ[3], SOURCES_READ[8]],
};
