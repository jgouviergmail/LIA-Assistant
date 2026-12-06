/**
 * What narrows the News feed, as an address can carry it: identities and enums, never the
 * private search words (they travel in the request's body).
 *
 * The filters are the ones a reader uses (owner, 2026-12-01): what was read, when it was
 * published — a named period first, two dates only when none fits — which sources, which
 * subjects, the original language, and the articles put aside. Since 2026-12-02 also what
 * an article is filed under — a fourth view, « my categories », reads the account's favourite
 * ones — and the advertising its curation set aside. How the list is DRAWN is the device's
 * choice (`lib/news/presentation`), not an address's.
 */
import type { Language } from '@/i18n/settings';
import { civilDateInstant } from '@/lib/civil-date-instant';
import { settingsSectionHref } from '@/lib/settings-sections';
import type { NewsContentRef, NewsQuery } from '@/types/news';
import { newsCategoriesOf, type NewsCategory } from './categories';

/** The views, in the order the page offers them (owner, 2026-12-05: the categories first). */
export const NEWS_VIEWS = ['all', 'categories', 'topics', 'saved'] as const;
export type NewsView = (typeof NEWS_VIEWS)[number];
export const NEWS_READ_CHOICES = ['all', 'unread', 'read'] as const;
/** A named period, or `custom`: the two dates the address then carries. */
export const NEWS_PERIODS = ['all', 'today', 'yesterday', 'week', 'custom'] as const;
export type NewsPeriod = (typeof NEWS_PERIODS)[number];

export interface NewsFilters {
  view: NewsView;
  source_ids: string[];
  topic_ids: string[];
  /** What the articles are filed under, any of them. */
  categories: NewsCategory[];
  read: (typeof NEWS_READ_CHOICES)[number];
  hidden: boolean;
  /** The advertising the account's curation set aside, instead of the regular feed. */
  set_aside: boolean;
  source_language: string;
  period: NewsPeriod;
  from: string;
  before: string;
}
export function isNewsIdentity(value: string): boolean {
  return /^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i.test(value);
}
function choice<T extends string>(raw: string | null, values: readonly T[], fallback: T): T {
  return values.find(value => value === raw) ?? fallback;
}
function day(value: string | null): string {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return '';
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
    ? value
    : '';
}
export function newsSourceLanguage(value: string): string {
  const tag = value.trim().replaceAll('_', '-');
  return /^[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{1,8})*$/.test(tag) && tag.length <= 50
    ? tag.toLowerCase()
    : '';
}
export function newsFiltersFrom(params: URLSearchParams): NewsFilters {
  const view = choice(params.get('view'), NEWS_VIEWS, 'all');
  const from = day(params.get('from'));
  const before = day(params.get('before'));
  // Two dates in an address are a custom period, whatever else it names.
  const named = choice(params.get('period'), NEWS_PERIODS, 'all');
  const period = from || before ? 'custom' : named === 'custom' ? 'all' : named;
  return {
    view,
    source_ids: [...new Set(params.getAll('source').filter(isNewsIdentity))].sort(),
    topic_ids: [...new Set(params.getAll('topic').filter(isNewsIdentity))].sort(),
    // A kept copy carries no label: neither filter follows into what was kept.
    categories: view === 'saved' ? [] : newsCategoriesOf(params.getAll('category')),
    read: view === 'saved' ? 'all' : choice(params.get('read'), NEWS_READ_CHOICES, 'all'),
    hidden: view !== 'saved' && params.get('hidden') === '1',
    set_aside: view !== 'saved' && params.get('aside') === '1',
    source_language: newsSourceLanguage(params.get('language') ?? ''),
    period,
    from: period === 'custom' ? from : '',
    before: period === 'custom' ? before : '',
  };
}
export function newsFiltersParams(filters: NewsFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.view !== 'all') params.set('view', filters.view);
  if (filters.read !== 'all') params.set('read', filters.read);
  if (filters.period === 'custom') {
    if (filters.from) params.set('from', filters.from);
    if (filters.before) params.set('before', filters.before);
  } else if (filters.period !== 'all') {
    params.set('period', filters.period);
  }
  filters.source_ids.forEach(id => params.append('source', id));
  filters.topic_ids.forEach(id => params.append('topic', id));
  filters.categories.forEach(category => params.append('category', category));
  if (filters.hidden) params.set('hidden', '1');
  if (filters.set_aside) params.set('aside', '1');
  const sourceLanguage = newsSourceLanguage(filters.source_language);
  if (sourceLanguage) params.set('language', sourceLanguage);
  return params;
}

/** The civil day an instant falls on in a time zone, as `YYYY-MM-DD`. */
function civilDay(at: Date, timeZone: string): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(at);
}

/** A civil day moved by whole days: calendar arithmetic, independent of any clock change. */
function shiftDay(civil: string, days: number): string {
  const moved = new Date(`${civil}T00:00:00Z`);
  moved.setUTCDate(moved.getUTCDate() + days);
  return moved.toISOString().slice(0, 10);
}

/**
 * The instants a period names, in the ACCOUNT's calendar: a day starts at its midnight
 * there, whatever the device's clock says.
 */
export function newsPeriodBounds(
  filters: Pick<NewsFilters, 'period' | 'from' | 'before'>,
  timeZone: string,
  now: Date
): { since: string | null; until: string | null } {
  const today = civilDay(now, timeZone);
  switch (filters.period) {
    case 'today':
      return { since: civilDateInstant(today, timeZone), until: null };
    case 'yesterday':
      return {
        since: civilDateInstant(shiftDay(today, -1), timeZone),
        until: civilDateInstant(today, timeZone),
      };
    case 'week':
      // Seven civil days, today included.
      return { since: civilDateInstant(shiftDay(today, -6), timeZone), until: null };
    case 'custom':
      return {
        since: filters.from ? civilDateInstant(filters.from, timeZone) : null,
        until: filters.before ? civilDateInstant(filters.before, timeZone) : null,
      };
    case 'all':
      return { since: null, until: null };
  }
}

export function newsQueryFor(
  filters: NewsFilters,
  search: string,
  timeZone: string,
  now: Date = new Date()
): NewsQuery {
  const { since, until } = newsPeriodBounds(filters, timeZone, now);
  if (since && until && since >= until) throw new RangeError('news_date_interval');
  const feed = filters.view !== 'saved';
  return {
    surface: feed ? 'feed' : 'saved',
    topics_only: filters.view === 'topics',
    source_ids: filters.source_ids,
    topic_ids: filters.topic_ids,
    categories: feed ? filters.categories : [],
    my_categories: filters.view === 'categories',
    set_aside: feed && filters.set_aside,
    search: search || null,
    read: filters.view === 'saved' ? 'all' : filters.read,
    hidden: filters.view !== 'saved' && filters.hidden,
    source_language: filters.source_language || null,
    since,
    until,
  };
}
export function newsSettingsHref(lng: Language): string {
  return settingsSectionHref(lng, 'news');
}

/** An empty filtered page says nothing about whether the person's whole library is empty. */
export function newsQueryHasNarrowing(query: NewsQuery): boolean {
  return [
    query.search,
    query.topics_only,
    query.source_ids?.length,
    query.topic_ids?.length,
    query.categories?.length,
    query.my_categories,
    query.set_aside,
    query.read && query.read !== 'all',
    query.hidden,
    query.source_language,
    query.since,
    query.until,
  ].some(Boolean);
}
export function newsArticleHref(lng: Language, ref: NewsContentRef): string {
  return ref.saved_id
    ? `/${lng}/dashboard/news/saved/${encodeURIComponent(ref.saved_id)}`
    : `/${lng}/dashboard/news/${encodeURIComponent(ref.article_id ?? '')}?revision=${encodeURIComponent(ref.revision_id ?? '')}`;
}
