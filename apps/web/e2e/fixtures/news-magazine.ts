/**
 * A page of the feed as the magazine meets it (owner, 2026-12-03): thirty articles of
 * real-world lengths from six sources — titles of 30 to 120 characters, one carrying a long
 * unbroken word, standfirsts from none to 300 characters — a third declaring no picture, two
 * whose picture is unknown (the image door decides), one whose picture fails, two pictured in
 * portrait, categories on most, two read, one advertisement, one corrected since it was read.
 *
 * Every word is invented for the fixture; the pictures are drawn here (no publisher asset, no
 * external fetch).
 */
import type { NewsCategory } from '../../src/lib/news/categories';
import type { NewsItem, NewsPageData, NewsSource } from '../../src/types/news';
import { newsSource } from './news';
import { feedPicture } from './news-feed';
import { readingRevision } from './news-reading';

const SOURCES = [
  ['d3b1c2a4-1e5f-4a6b-8c7d-9e0f1a2b3c01', 'Public Science'],
  ['d3b1c2a4-1e5f-4a6b-8c7d-9e0f1a2b3c02', 'The Harbour Post'],
  ['d3b1c2a4-1e5f-4a6b-8c7d-9e0f1a2b3c03', 'Open Economy Review'],
  ['d3b1c2a4-1e5f-4a6b-8c7d-9e0f1a2b3c04', 'City Desk'],
  ['d3b1c2a4-1e5f-4a6b-8c7d-9e0f1a2b3c05', 'Continental Wire'],
  ['d3b1c2a4-1e5f-4a6b-8c7d-9e0f1a2b3c06', 'Tech Ledger'],
] as const;

export const magazineSources: NewsSource[] = SOURCES.map(([id, label]) => ({
  ...newsSource,
  id,
  source_id: id,
  label,
  url: `https://${label.toLowerCase().replaceAll(' ', '-')}.example/feed`,
}));

/** How an article's picture answers: drawn landscape or portrait, none declared, unknown, failing. */
export type MagazinePicture = 'landscape' | 'portrait' | 'none' | 'unknown' | 'failing';

interface Story {
  title: string;
  lead: string;
  source: number;
  picture: MagazinePicture;
  categories: NewsCategory[];
}

const STORIES: Story[] = [
  {
    title: 'Twelve years of measurements redraw the map of a changing coastline, and the sea is not the only cause',
    lead: 'A research team publishes the complete series of its observations along four hundred kilometres of shore. It says what they establish, what they do not, and which harbours will have to move their defences first.',
    source: 0,
    picture: 'landscape',
    categories: ['planet', 'science'],
  },
  {
    title: 'The harbour ferry returns to a winter timetable on Monday',
    lead: 'Crossings start an hour later and the last boat leaves at 21:40; the operator blames maintenance on the east pier.',
    source: 1,
    picture: 'landscape',
    categories: ['news'],
  },
  {
    title: 'Central bank holds its rate and trims next year’s growth forecast to 0.8 per cent',
    lead: 'The committee was unanimous. Its statement points at energy prices and a slower housing market, and leaves the door open to a cut in March.',
    source: 2,
    picture: 'none',
    categories: ['economy'],
  },
  {
    title: 'A solar roof for every public school: the city publishes its plan',
    lead: 'Forty-two buildings in three years, financed by the regional grid fund and a loan voted in March.',
    source: 3,
    picture: 'landscape',
    categories: ['planet', 'politics'],
  },
  {
    title: 'Portrait of the conductor who rebuilt a provincial orchestra from nine musicians to sixty',
    lead: 'She arrived in a hall with a leaking roof and a season of four concerts. Twenty years later the orchestra tours abroad and teaches four hundred children a week.',
    source: 4,
    picture: 'portrait',
    categories: ['culture'],
  },
  {
    title: 'Why the night sky looks brighter this week',
    lead: 'Three planets line up before dawn. An astronomer explains where to look, and what a phone camera can catch.',
    source: 0,
    picture: 'none',
    categories: ['science'],
  },
  {
    title: 'Council votes a new public library for the northern district',
    lead: 'The building opens in two years on the site of the former depot, with a reading room open until midnight.',
    source: 3,
    picture: 'landscape',
    categories: [],
  },
  {
    title: 'Shipping costs fall for the fourth month in a row',
    lead: 'Rates on the main routes are back to their level of two years ago, the weekly index shows.',
    source: 2,
    picture: 'unknown',
    categories: ['economy', 'international'],
  },
  {
    title: 'The old lighthouse opens to visitors after three years of works',
    lead: '',
    source: 1,
    picture: 'landscape',
    categories: ['culture'],
  },
  {
    title: 'Grid operator warns of a tight January if the cold lasts more than a fortnight',
    lead: 'Reserves are adequate in a mild winter, its seasonal outlook says, and thin in a long cold spell. Households are asked to shift their heaviest uses away from the evening peak.',
    source: 2,
    picture: 'none',
    categories: ['planet', 'economy'],
  },
  {
    title: 'Chip makers race to build smaller factories closer to their customers',
    lead: 'Three projects announced this autumn bet on plants a tenth the size of the giants, built in eighteen months instead of five years.',
    source: 5,
    picture: 'landscape',
    categories: ['technology', 'economy'],
  },
  {
    title: 'Regional elections: the four questions that will decide the second round',
    lead: 'Turnout, alliances, the rural vote and a debate nobody expected: what to watch on Sunday evening.',
    source: 4,
    picture: 'failing',
    categories: ['politics'],
  },
  {
    title: 'Physicians explain pneumonoultramicroscopicsilicovolcanoconiosis to a jury',
    lead: 'The longest word of the dictionary names a real disease, and a court case now turns on it.',
    source: 0,
    picture: 'none',
    categories: ['health'],
  },
  {
    title: 'Rail strike suspended after an agreement on night shifts',
    lead: 'Trains run normally from tomorrow morning; the unions will consult their members over the weekend.',
    source: 4,
    picture: 'landscape',
    categories: [],
  },
  {
    title: 'A new species of frog found in a botanical garden greenhouse',
    lead: 'It had lived among the orchids for at least a decade. Its call was first taken for a broken pump.',
    source: 0,
    picture: 'landscape',
    categories: ['science', 'planet'],
  },
  {
    title: 'Startups turn to open models after a year of rising prices',
    lead: 'Founders interviewed in six cities describe the same arithmetic: what an hour of compute cost them in January and what it costs now.',
    source: 5,
    picture: 'none',
    categories: ['technology'],
  },
  {
    title: 'The last weaver of the valley teaches her craft to a new generation, one loom at a time, in a barn she rebuilt herself',
    lead: 'Every Saturday a dozen students learn the patterns her grandmother wove. The waiting list runs to next spring.',
    source: 1,
    picture: 'portrait',
    categories: ['culture'],
  },
  {
    title: 'Water rates to rise by four per cent in January',
    lead: 'The utility says the increase pays for replacing a third of the pipes laid before 1960.',
    source: 3,
    picture: 'landscape',
    categories: ['economy'],
  },
  {
    title: 'Football: the youth team reaches its first national final',
    lead: 'A late goal in extra time sends the under-17s to the stadium in the capital on the fourteenth.',
    source: 1,
    picture: 'none',
    categories: ['sport'],
  },
  {
    title: 'Four questions to ask before buying a heat pump this winter',
    lead: 'Sizing, noise, the electrician and the subsidy forms: an engineer answers the readers’ letters.',
    source: 2,
    picture: 'unknown',
    categories: ['planet'],
  },
  {
    title: 'Sponsored: discover the new range of winter tyres',
    lead: 'Grip on snow and ice tested on three surfaces.',
    source: 5,
    picture: 'landscape',
    categories: ['misc'],
  },
  {
    title: 'Hospital waiting times fall for the first time in three years',
    lead: 'The median wait for a planned operation is down to eleven weeks; the emergency department remains under pressure at night.',
    source: 4,
    picture: 'none',
    categories: ['health'],
  },
  {
    title: 'Museum returns a carved door to the village it was taken from',
    lead: 'The door left in 1911. Its return closes a request opened by the village school forty years ago.',
    source: 1,
    picture: 'landscape',
    categories: [],
  },
  {
    title: 'Why your phone battery drains faster in the cold',
    lead: '',
    source: 5,
    picture: 'landscape',
    categories: ['technology', 'science'],
  },
  {
    title: 'Bridge repairs close the river crossing for six weekends',
    lead: 'Buses replace the trams between the two banks on Saturdays and Sundays until the end of January.',
    source: 3,
    picture: 'none',
    categories: ['news'],
  },
  {
    title: 'Trade talks resume between the two blocs after an eight-month pause',
    lead: 'Negotiators meet in Geneva on Tuesday. Agriculture and car parts remain the two sticking points.',
    source: 4,
    picture: 'landscape',
    categories: ['international', 'economy'],
  },
  {
    title: 'Volunteers count the city’s trees, one street at a time',
    lead: 'The census will tell which neighbourhoods lack shade in summer and where the next plantings go.',
    source: 3,
    picture: 'landscape',
    categories: ['planet'],
  },
  {
    title: 'Opinion: the four-day week deserves a fair trial',
    lead: 'Six months of figures from forty firms suggest the debate has been about the wrong question.',
    source: 2,
    picture: 'none',
    categories: ['opinion'],
  },
  {
    title: 'Ski resorts open early after the first heavy snowfall',
    lead: 'Five stations open this weekend, a fortnight ahead of the usual calendar.',
    source: 4,
    picture: 'landscape',
    categories: ['sport'],
  },
  {
    title: 'A quiet record: the country’s rivers ran cleaner this year than in any year measured',
    lead: 'The annual survey of nine hundred stations finds the lowest nitrate levels since monitoring began in 1971, and names three rivers that did not improve.',
    source: 0,
    picture: 'none',
    categories: ['planet', 'science'],
  },
];

/** Every picture state, by article. */
export const magazinePictures: readonly MagazinePicture[] = STORIES.map(story => story.picture);

function hasImage(picture: MagazinePicture): boolean | null {
  if (picture === 'none') return false;
  return picture === 'unknown' ? null : true;
}

export const magazineItems: NewsItem[] = STORIES.map((story, index) => {
  const id = `5f0c2a9e-7b3d-4c1e-9a8f-0d6e2b4c${String(index).padStart(4, '0')}`;
  // One every thirty-five minutes back from 9:40 UTC on 3 December.
  const published = new Date(Date.UTC(2026, 11, 3, 9, 40) - index * 35 * 60_000).toISOString();
  return {
    id,
    has_image: hasImage(story.picture),
    has_source: true,
    ref: { article_id: id, revision_id: readingRevision },
    subscription_id: SOURCES[story.source][0],
    source_label: SOURCES[story.source][1],
    title: story.title,
    preview: story.lead || null,
    figures_to_check: [],
    translation: 'ready',
    published_at: published,
    first_seen_at: published,
    order_at: published,
    content_kind: 'excerpt',
    source_language: 'en',
    is_read: index === 3 || index === 13,
    updated_since_read: index === 13,
    state_version: 0,
    saved_id: null,
    categories: story.categories,
    commercial: index === 20 ? true : null,
  };
});

export function magazinePage(items: NewsItem[] = magazineItems): NewsPageData {
  return {
    language: 'en',
    total: 148,
    unread: 81,
    unsearchable: 0,
    untranslatable: 0,
    unlabelled: 0,
    set_aside: 0,
    by_source: Object.fromEntries(SOURCES.map(([id]) => [id, 25])),
    by_translation: { ready: 148 },
    snapshot_at: '2026-12-03T09:45:00Z',
    selection_version: 'fixture-magazine',
    next_cursor: 'next-page',
    items,
  };
}

/** A drawn portrait: a figure on a tinted ground, taller than wide. */
function portrait(seed: number): string {
  const hue = (seed * 53 + 20) % 360;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 640">
<rect width="480" height="640" fill="hsl(${hue} 35% 80%)"/>
<circle cx="240" cy="230" r="96" fill="hsl(${hue} 30% 42%)"/>
<path d="M60 640 C80 430 400 430 420 640 Z" fill="hsl(${hue} 32% 34%)"/>
</svg>`;
}

/** What the image door answers for the article at `index`: a picture, or `null` for a 503. */
export function magazinePicture(index: number): string | null {
  const picture = magazinePictures[index];
  if (picture === 'failing') return null;
  return picture === 'portrait' ? portrait(index) : feedPicture(index);
}
