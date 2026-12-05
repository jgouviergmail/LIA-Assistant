/**
 * The v6.0.0 spaces in the public campaign: Writing, the Theatre, the Language Quarter and
 * Focus, rendered by the real pages over fictional, typed answers. No model, provider or
 * account is involved; every figure shown is computed from the rows it describes.
 */
import type { FocusInterval, FocusShared, FocusWorkspace } from '../../src/types/focus';
import { preferences } from '../../src/components/media/__tests__/fixtures';
import type { LanguageLearner, NotebookEntry, ReviewQueue } from '../../src/types/language';
import type {
  CinemaFilm,
  CinemaGenre,
  CinemaPage,
  MediaPreferences,
  TvBroadcast,
  TvGenre,
  TvGuide,
  WatchlistIds,
} from '../../src/types/media';
import type { TrainingAttempt, TrainingFeedback } from '../../src/types/training';
import type {
  WritingAssistUsagePage,
  WritingProposal,
  WritingProposalReview,
} from '../../src/types/writing';
import { activeFocusInterval, focusWorkspace } from '../fixtures/focus-session';
import { ITALIAN_QUARTER, LANGUAGE_CATALOG } from '../fixtures/language-catalog';
import { theatreAttempt, theatreWorkspace } from '../fixtures/training';
import { PROOF_TIME } from './landing-proof-data';

/** The capture clock, the same instant as every other public scene. */
const SPACES_TIME = PROOF_TIME;
const at = (minutes: number) => new Date(Date.parse(SPACES_TIME) + minutes * 60000).toISOString();

export const SPACES_NAMES = [
  'writing',
  'media',
  'media-cinema',
  'theatre',
  'language-quarter',
  'focus',
] as const;

// --- Writing: a Markdown note and one proposal of LIA, read as tracked changes -----------

export const WRITING_DOCUMENT_ID = '00000000-0000-4000-8000-0000000000d1';
const WRITING_PROPOSAL_ID = '00000000-0000-4000-8000-0000000000d2';
export const WRITING_TITLE = 'Atlas launch note';
const WRITING_TEXT = [
  `# ${WRITING_TITLE}`,
  '',
  'The prototype passed its Friday review. We open the pilot to twelve families on Monday, with a short guide and a support line.',
  '',
  '## What the pilot tests',
  '',
  '- Whether a family can set up the kit alone, in under twenty minutes.',
  '- Whether the weekly summary is read, and acted on.',
  '- Whether the support line is still needed after the first day.',
  '',
  '## Timeline',
  '',
  'The team will collect feedback every evening and decide on the next release at the end of the week. The supplier confirms the delivery date today; if it moves to 22 October, the pilot starts with the first batch.',
  '',
  '## Roles',
  '',
  'Morgan coordinates the pilot and the families’ questions. Sam follows the interface notes, Camille the accessibility checks, and Alex writes the weekly summary.',
  '',
  '## Open questions',
  '',
  '1. Can the first batch leave on 19 October?',
  '2. Who answers the support line on the weekend?',
].join('\n');
const WRITING_PROPOSED = [
  `# ${WRITING_TITLE}`,
  '',
  'The prototype passed its Friday review. On Monday we open the pilot to twelve families, with a short guide and a dedicated support line.',
  '',
  '## What the pilot tests',
  '',
  '- Whether a family can set up the kit on its own in under twenty minutes.',
  '- Whether the weekly summary is read, and acted on.',
  '- Whether the support line is still needed after the first day.',
  '',
  '## Timeline',
  '',
  'The team collects feedback every evening and decides on the next release at the end of the week. Studio North confirms the delivery date today; if it moves to 22 October, the pilot starts with the first batch.',
  '',
  '## Roles',
  '',
  'Morgan coordinates the pilot and the families’ questions. Sam follows the interface notes, Camille the accessibility checks, and Alex writes the weekly summary.',
  '',
  '## Open questions',
  '',
  '1. Can the first batch leave on 19 October?',
  '2. Who answers the support line at the weekend?',
].join('\n');
export const WRITING_PROPOSAL_NOTE =
  'Sentences tightened, the supplier named and the support line made explicit.';

const writingDocument = {
  id: WRITING_DOCUMENT_ID,
  title: WRITING_TITLE,
  format: 'md',
  revision: 1,
  created_at: at(-90),
  updated_at: at(-12),
  archived: false,
  has_original: false,
};
const writingProposal: WritingProposal = {
  id: WRITING_PROPOSAL_ID,
  revision: 1,
  state: 'pending',
  stale: false,
  created_at: at(-4),
  applied_revision: null,
  summary: {
    note: WRITING_PROPOSAL_NOTE,
    partial: false,
    source_status: { web: 'not_requested', knowledge: 'not_requested' },
    sources: [],
    has_changes: true,
  },
};
/** The one request that wrote the proposal, measured: the document's usage is its own. */
const writingUsage: WritingAssistUsagePage = {
  items: [
    {
      id: '00000000-0000-4000-8000-0000000000d3',
      kind: 'assist',
      state: 'ready',
      proposal_id: WRITING_PROPOSAL_ID,
      error_code: null,
      created_at: at(-5),
      usage: { tokens: 2140, cost_eur: '0.0031' },
      accounting_pending: false,
    },
  ],
  total: 1,
  page_size: 25,
  measured: 1,
  pending: 0,
  totals: { tokens: 2140, cost_eur: '0.0031' },
};
const writingReview: WritingProposalReview = {
  proposal_id: WRITING_PROPOSAL_ID,
  upload_max_bytes: 21_000_000,
  format: 'md',
  initial: WRITING_TEXT,
  final: WRITING_PROPOSED,
  native: null,
  revision_ids: [],
  revision_author: null,
  revision_date: null,
  pending_word_revisions: false,
};

// --- Media: tonight's guide in the United Kingdom, as English reads it, and the cinemas ----

export const MEDIA_FILM_TITLE = 'The Long Way Home';
export const MEDIA_CINEMA_TITLE = 'The Quiet Orchard';
/**
 * A Media picture is one the server composes; the capture answers each address with the
 * generated still or poster at that position of `media-stills/manifest.json` (stills first,
 * then the cinema's posters).
 */
const picture = (index: number) => `/api/v1/media/images/demo-${index}`;
/** 20:00 in London on the capture's day (BST, UTC+1), plus minutes. */
const evening = (minutes: number) =>
  new Date(Date.UTC(2026, 9, 12, 19, 0) + minutes * 60000).toISOString();
const EVENING: ReadonlyArray<{
  id: string;
  name: string;
  title: string;
  genre: TvGenre;
  synopsis: string;
  from: number;
  to: number;
  /** TMDB's reading of a film: its id, year, rating and votes. */
  film?: { tmdb_id: number; year: number; vote_average: number; vote_count: number };
}> = [
  {
    id: 'BBC.One.EastHD.uk',
    name: 'BBC One',
    title: MEDIA_FILM_TITLE,
    genre: 'movie',
    synopsis: 'A man returns to the town he grew up in to understand what drove his family apart.',
    from: 10,
    to: 120,
    film: { tmdb_id: 7, year: 2024, vote_average: 7.4, vote_count: 1234 },
  },
  {
    id: 'BBC.Two.HD.uk',
    name: 'BBC Two',
    title: 'Villages of the South',
    genre: 'documentary',
    synopsis: 'A journey through hilltop villages and the people who keep them alive.',
    from: 0,
    to: 60,
  },
  {
    id: 'ITV1.HD.uk',
    name: 'ITV1',
    title: 'Night Inquiries',
    genre: 'series',
    synopsis: 'A detective reopens a case closed twenty years ago.',
    from: 0,
    to: 60,
  },
  {
    id: 'Channel.4.HD.uk',
    name: 'Channel 4',
    title: 'The Great Kitchen',
    genre: 'entertainment',
    synopsis: 'Eight cooks, one kitchen, one final.',
    from: 0,
    to: 90,
  },
  {
    id: 'Channel.5.HD.uk',
    name: 'Channel 5',
    title: 'Evening Match',
    genre: 'sport',
    synopsis: 'The match of the evening, live.',
    from: 15,
    to: 125,
  },
  {
    id: 'BBC.Four.HD.uk',
    name: 'BBC Four',
    title: 'Music on the Rails',
    genre: 'music',
    synopsis: 'An orchestra crosses Europe by train.',
    from: 30,
    to: 120,
  },
  {
    id: 'Film4.HD.uk',
    name: 'Film4',
    title: 'Harbour Lights',
    genre: 'movie',
    synopsis: 'Two old friends reopen the harbour café their mothers ran, one summer too late.',
    from: 0,
    to: 105,
    film: { tmdb_id: 11, year: 2023, vote_average: 7.1, vote_count: 862 },
  },
  {
    id: 'More4.HD.uk',
    name: 'More4',
    title: 'Homes by the Sea',
    genre: 'documentary',
    synopsis: 'A couple builds a timber house on a windswept clifftop.',
    from: 0,
    to: 60,
  },
  {
    id: 'E4.HD.uk',
    name: 'E4',
    title: 'Late Night Stories',
    genre: 'series',
    synopsis: 'Four flatmates, one kitchen table and the stories that start at midnight.',
    from: 30,
    to: 60,
  },
  {
    id: 'Sky.Arts.HD.uk',
    name: 'Sky Arts',
    title: 'Painters at Work',
    genre: 'culture',
    synopsis: 'A painter starts a canvas at dawn and lets the cameras stay until it is finished.',
    from: 0,
    to: 60,
  },
];
const broadcast = (plan: (typeof EVENING)[number], index: number): TvBroadcast => ({
  channel_id: plan.id,
  start_at: evening(plan.from),
  stop_at: evening(plan.to),
  title: plan.title,
  subtitle: null,
  synopsis: plan.synopsis,
  synopsis_cut: false,
  categories: [],
  genre: plan.genre,
  image_url: picture(index),
  age_rating: null,
  rating: null,
  star_rating: null,
  season: plan.genre === 'series' ? 2 : null,
  episode: plan.genre === 'series' ? 4 : null,
  year: plan.film?.year ?? 2025,
  countries: [],
  is_new: plan.genre === 'series',
  is_rerun: false,
  has_subtitles: true,
  audio_described: false,
  // A film's poster is TMDB's: none generated for the films of the evening's guide.
  film: plan.film ? { ...plan.film, title: plan.title, poster_url: null } : null,
});
const mediaGuide: TvGuide = {
  country: 'GB',
  zone: 'Europe/London',
  view: 'prime',
  state: 'ready',
  day: '2026-10-12',
  days: ['2026-10-12', '2026-10-13', '2026-10-14', '2026-10-15', '2026-10-16'],
  window_start: new Date(Date.UTC(2026, 9, 12, 17, 0)).toISOString(),
  window_end: new Date(Date.UTC(2026, 9, 13, 0, 0)).toISOString(),
  now: SPACES_TIME,
  channels: EVENING.map((plan, index) => ({
    channel: { source_id: plan.id, name: plan.name, logo_url: null, rank: index + 1 },
    broadcasts: [broadcast(plan, index)],
    following: null,
  })),
  total_channels: EVENING.length,
  offset: 0,
  limit: 20,
  genres_available: true,
  source: { name: 'epgshare01', url: 'https://epgshare01.online/' },
};

/** TMDB's genres the cinema's films carry, as English names them. */
const GENRES: CinemaGenre[] = [
  { id: 12, name: 'Adventure' },
  { id: 16, name: 'Animation' },
  { id: 35, name: 'Comedy' },
  { id: 80, name: 'Crime' },
  { id: 99, name: 'Documentary' },
  { id: 18, name: 'Drama' },
  { id: 10751, name: 'Family' },
  { id: 10402, name: 'Music' },
  { id: 10749, name: 'Romance' },
  { id: 878, name: 'Science Fiction' },
  { id: 53, name: 'Thriller' },
];
/** In cinemas this week: two rows of six posters, after the guide's ten stills. */
const CINEMA: ReadonlyArray<
  Pick<
    CinemaFilm,
    'tmdb_id' | 'title' | 'release_date' | 'genre_ids' | 'vote_average' | 'vote_count' | 'overview'
  >
> = [
  {
    tmdb_id: 9101,
    title: 'Northern Lights Express',
    release_date: '2026-10-09',
    genre_ids: [12, 10751],
    vote_average: 7.6,
    vote_count: 842,
    overview:
      'A night train, a missing ticket and the aurora: a family crosses the north in one night.',
  },
  {
    tmdb_id: 9102,
    title: MEDIA_CINEMA_TITLE,
    release_date: '2026-09-25',
    genre_ids: [18],
    vote_average: 7.9,
    vote_count: 1312,
    overview: 'A grandmother teaches her granddaughter the orchard she is about to sell.',
  },
  {
    tmdb_id: 9103,
    title: 'Signal Lost',
    release_date: '2026-10-07',
    genre_ids: [878, 53],
    vote_average: 7.1,
    vote_count: 2210,
    overview:
      'Alone on Mars, an engineer hears an answer from a station that went silent years ago.',
  },
  {
    tmdb_id: 9104,
    title: 'Paper Kites',
    release_date: '2026-10-02',
    genre_ids: [16, 10751],
    vote_average: 8.2,
    vote_count: 963,
    overview: 'Two children build a kite big enough to carry a letter across the sea.',
  },
  {
    tmdb_id: 9105,
    title: 'Last Call at the Blue Room',
    release_date: '2026-09-18',
    genre_ids: [80, 10402],
    vote_average: 7.3,
    vote_count: 655,
    overview: 'A jazz singer, a missing trumpet and the last night of a famous club.',
  },
  {
    tmdb_id: 9106,
    title: 'Summit',
    release_date: '2026-10-09',
    genre_ids: [99],
    vote_average: 8.1,
    vote_count: 412,
    overview: 'Three climbers, one ridge and the hundred metres that decide everything.',
  },
  {
    tmdb_id: 9107,
    title: 'The Recipe',
    release_date: '2026-09-30',
    genre_ids: [35],
    vote_average: 6.9,
    vote_count: 1508,
    overview: 'Three generations, one restaurant kitchen and a recipe nobody wrote down.',
  },
  {
    tmdb_id: 9108,
    title: 'Tidewater',
    release_date: '2026-10-07',
    genre_ids: [10749, 18],
    vote_average: 6.8,
    vote_count: 388,
    overview: 'Two strangers keep meeting on a tidal beach, between two tides.',
  },
  {
    tmdb_id: 9109,
    title: 'Glass Harbour',
    release_date: '2026-09-23',
    genre_ids: [53, 80],
    vote_average: 7.2,
    vote_count: 1904,
    overview: 'A port authority analyst finds one container that no manifest ever listed.',
  },
  {
    tmdb_id: 9110,
    title: 'Wild Ponies',
    release_date: '2026-10-02',
    genre_ids: [12, 10751],
    vote_average: 7.8,
    vote_count: 517,
    overview: 'Two children and two ponies, one summer on an island the tide cuts off twice a day.',
  },
  {
    tmdb_id: 9111,
    title: 'Overture',
    release_date: '2026-09-16',
    genre_ids: [18, 10402],
    vote_average: 7.5,
    vote_count: 733,
    overview: 'A young conductor has one week to save the orchestra that trained her.',
  },
  {
    tmdb_id: 9112,
    title: 'Second Spring',
    release_date: '2026-09-30',
    genre_ids: [35, 10749],
    vote_average: 7.1,
    vote_count: 1121,
    overview: 'Two widowed neighbours buy the same vintage scooter on the same morning.',
  },
];
const cinemaFilms: CinemaFilm[] = CINEMA.map((film, index) => ({
  ...film,
  original_title: film.title,
  original_language: 'en',
  poster_url: picture(EVENING.length + index),
  backdrop_url: null,
}));
const cinemaPage: CinemaPage = {
  country: 'GB',
  view: 'all',
  state: 'ready',
  unavailable_reason: null,
  today: '2026-10-12',
  week_start: '2026-10-12',
  week_end: '2026-10-18',
  items: cinemaFilms,
  total: cinemaFilms.length,
  offset: 0,
  limit: 20,
  complete: true,
  origin: null,
  origin_unread: 0,
};
const mediaPreferences: MediaPreferences = preferences({
  country: 'GB',
  country_chosen: null,
  tv_view: 'prime',
  cinema_view: 'all',
  favorite_channels: ['BBC.Four.HD.uk'],
  favorite_channels_max: 40,
  countries: [{ code: 'GB', zone: 'Europe/London' }],
  reminder_lead_minutes: 5,
  reminder_lead_minutes_max: 120,
  airing_alerts: true,
  airing_alert_lead_hours: 12,
  airing_alert_lead_hours_min: 1,
  airing_alert_lead_hours_max: 48,
  airing_alert_start_hour: 8,
  airing_alert_end_hour: 22,
  favorite_tv_genres: ['documentary'],
  favorite_cinema_genres: [18],
  favorite_cinema_genres_max: 30,
});
/** On Alex's list: tonight's film on TV, and a film in cinemas this week. */
const mediaKept: WatchlistIds = { tmdb_ids: [7, 9102], watchlist_max: 200 };

// --- Theatre: a rehearsal of a boundary, its written feedback quoting what was said ------

const THEATRE_LIMIT =
  'I understand it is urgent. I can help on Monday, but Friday stays for the report in progress.';
const theatreEvidence: TrainingAttempt['evidence'] = [
  {
    id: 'person-1',
    sequence: 1,
    speaker: 'person',
    provenance: 'typed',
    text: 'I cannot take this on Friday. I need to finish the report we already agreed on.',
    created_at: at(-30),
  },
  {
    id: 'actor-1',
    sequence: 2,
    speaker: 'actor',
    provenance: 'generated',
    text: 'But this new topic is urgent. Could you not move your report?',
    created_at: at(-29),
  },
  {
    id: 'person-2',
    sequence: 3,
    speaker: 'person',
    provenance: 'typed',
    text: THEATRE_LIMIT,
    created_at: at(-28),
  },
];
const theatreFeedback: TrainingFeedback = {
  execution_id: 'feedback-current',
  created_at: at(-20),
  evidence_ids: theatreEvidence.map(piece => piece.id),
  evidence_revision: 1,
  policy_version: 'v1',
  slot: 'theatre_feedback',
  feedback: {
    overall_assessment:
      'You kept a clear position while acknowledging what the other person needs. Offering Monday gives the exchange a concrete next step. The main difficulty remains the opening: your limit arrives after the explanation.',
    observations: [
      {
        evidence_id: 'person-1',
        criterion: 'clarity',
        quote: theatreEvidence[0].text,
        comment:
          'Your priority is clear from the first sentence, and the constraint is explained without piling up reasons.',
      },
      {
        evidence_id: 'person-2',
        criterion: 'boundary',
        quote: THEATRE_LIMIT,
        comment:
          'You hold your limit despite the pressure, and Monday makes your availability concrete. State the limit before the offer to make it firmer.',
      },
      {
        evidence_id: 'person-2',
        criterion: 'acknowledgement',
        quote: 'I understand it is urgent.',
        comment:
          'You recognise the urgency without promising to solve it at once, which keeps the conversation open.',
      },
      {
        evidence_id: 'person-2',
        criterion: 'next_step',
        quote: 'I can help on Monday',
        comment:
          'You offer a way forward. A time slot or a short question would now check that it meets the real need.',
      },
    ],
    alternative:
      'I can see this matters to you. Friday is already set aside for the report we agreed to finish.\n\nI can take the new topic on Monday morning, or give you half an hour today to frame it.',
    next_goal:
      'In the next rehearsal, state your limit in one sentence, then offer a single concrete option.',
  },
};
export const THEATRE_TITLE = 'Protect my Friday';
const theatreReview = theatreAttempt({
  phase: 'review',
  created_at: at(-35),
  started_at: at(-31),
  expires_at: at(60 * 24 * 30),
  usage: {
    recorded_runs: 3,
    pending_runs: 0,
    unavailable_runs: 0,
    prompt_tokens: 5400,
    completion_tokens: 1250,
    cached_tokens: 0,
    cost_eur: '0.009',
  },
  preparation: {
    ...theatreAttempt().preparation,
    title: THEATRE_TITLE,
    goal: 'Set a clear limit while offering realistic help',
  },
  evidence: theatreEvidence,
  feedback: [theatreFeedback],
});

// --- Language Quarter: an Italian learner, the catalogue and three words due --------------

const italianLearner: LanguageLearner = {
  language: 'it',
  level: 'A2',
  explanation_language: 'en',
  variant: 'it-IT',
  goals: 'A week in Bologna',
  revision: 1,
  created_at: at(-60 * 24 * 9),
  practised_at: at(-60 * 24),
};
const dueEntry = (id: string, term: string, gloss: string): NotebookEntry => ({
  id,
  language: 'it',
  kind: 'word',
  term,
  gloss,
  example: '',
  note: '',
  origin: 'debrief',
  source_attempt_id: null,
  status: 'learning',
  due_at: at(-60),
  last_review_at: at(-60 * 24),
  reps: 2,
  lapses: 0,
  revision: 1,
  created_at: at(-60 * 24 * 3),
});
const dueWords: ReviewQueue = {
  language: 'it',
  due_total: 3,
  new_total: 0,
  new_allowance: 15,
  items: [
    dueEntry('e1', 'il binario', 'the platform'),
    dueEntry('e2', 'la coincidenza', 'the connection'),
    dueEntry('e3', 'il supplemento', 'the surcharge'),
  ],
};

// --- Focus: a session under way, twenty minutes left -----------------------------------

export const FOCUS_INTENTION = 'Write the project introduction';
const focusCurrent: FocusInterval = activeFocusInterval(Date.parse(SPACES_TIME));
const focusState: FocusWorkspace = {
  ...focusWorkspace(),
  server_now: SPACES_TIME,
  current: focusCurrent,
  intervals: [focusCurrent],
  history_total: 1,
};
/**
 * The session runs in a shared rhythm Sam opened for the team: four people, one common end
 * (ADR focus_together). Alex is the signed-in account, a guest of Sam's rhythm.
 */
const focusTogether: FocusShared = {
  server_now: SPACES_TIME,
  rhythms: [
    {
      id: 'capture-rhythm',
      revision: 4,
      state: 'running',
      membership: 'joined',
      duration_seconds: 1500,
      deadline_at: focusCurrent.deadline_at,
      valid_until: '2026-10-12T09:00:00Z',
      admission_closed: true,
      participants: [
        { id: 'capture-peer-sam', name: 'Sam Demo', organizer: true },
        { id: '00000000-0000-4000-8000-000000000001', name: 'Alex Demo', organizer: false },
        { id: 'capture-peer-camille', name: 'Camille Demo', organizer: false },
        { id: 'capture-peer-morgan', name: 'Morgan Demo', organizer: false },
      ],
    },
  ],
};

/** The four spaces' reads, every one a GET the page makes on load or on the shown step. */
export function spacesScreenshotRoutes() {
  const writing = `**/api/v1/writing/${WRITING_DOCUMENT_ID}`;
  return [
    {
      url: { regex: `\\/api\\/v1\\/writing\\/${WRITING_DOCUMENT_ID}(?:\\?[^#]*)?$` },
      json: { document: writingDocument, text: WRITING_TEXT },
    },
    { url: `${writing}/assists`, json: [] },
    { url: `${writing}/proposals`, json: [writingProposal] },
    { url: `${writing}/proposals/${WRITING_PROPOSAL_ID}/review`, json: writingReview },
    {
      url: { regex: '\\/api\\/v1\\/writing\\/[^/]+\\/assists\\/usage(?:\\?|$)' },
      json: writingUsage,
    },
    {
      url: { regex: '\\/api\\/v1\\/training\\/theatre(?:\\?.*)?$' },
      json: { ...theatreWorkspace(theatreReview), server_now: SPACES_TIME },
    },
    { url: `**/api/v1/training/attempts/${theatreReview.id}`, json: theatreReview },
    { url: `**/api/v1/training/attempts/${theatreReview.id}/saved-outcome`, json: null },
    { url: '**/api/v1/language/catalog', json: LANGUAGE_CATALOG },
    {
      url: { regex: '\\/api\\/v1\\/language\\/learners$' },
      json: { learners: [italianLearner], goals_chars: 600 },
    },
    { url: { regex: '\\/api\\/v1\\/language\\/quarter\\?' }, json: ITALIAN_QUARTER },
    { url: { regex: '\\/api\\/v1\\/language\\/review-queue\\?' }, json: dueWords },
    {
      url: { regex: '\\/api\\/v1\\/training\\/language(?:\\?.*)?$' },
      json: { ...theatreWorkspace(), server_now: SPACES_TIME, active_attempts: {} },
    },
    { url: { regex: '\\/api\\/v1\\/focus(?:\\?.*)?$' }, json: focusState },
    { url: '**/api/v1/focus/shared', json: focusTogether },
    { url: { regex: '\\/api\\/v1\\/media\\/preferences(?:\\?.*)?$' }, json: mediaPreferences },
    { url: { regex: '\\/api\\/v1\\/media\\/tv\\/guide(?:\\?.*)?$' }, json: mediaGuide },
    { url: { regex: '\\/api\\/v1\\/media\\/watchlist\\/ids$' }, json: mediaKept },
    { url: { regex: '\\/api\\/v1\\/media\\/cinema\\/genres(?:\\?.*)?$' }, json: GENRES },
    { url: { regex: '\\/api\\/v1\\/media\\/cinema(?:\\?.*)?$' }, json: cinemaPage },
  ];
}
