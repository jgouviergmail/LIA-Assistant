/**
 * What a card of the feed says, in the application's language (ADR-422).
 *
 * The server sends facts — a `label_key` and its values — never words (ADR-323): one wording per
 * key below, each a short list of parts joined on the card. A value a wording cannot read is left
 * out, never guessed — a member of a vocabulary this page does not know included (`memberOf`),
 * never written as its key. A card with no title of its own (a day of health, a day's weather) is
 * named from its facts; any other, by its kind.
 */
import { formatList, formatNumber } from '@/lib/format';
import { eventLabelKey } from '@/lib/workboard/display';

import type { FeedCard, FeedFact } from './schemas';
import { dayAndHour, dayWord, hourOf, type WhenContext } from './when';

type Values = FeedFact['values'];
type Part = string | null;
type Wording = (values: Values, ctx: WhenContext) => Part[];

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null;
}

/** A few words (a film's genres), the empty ones left out; none when the value is no list. */
function words(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((word): word is string => typeof word === 'string' && !!word.trim())
    : [];
}

function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/**
 * A member of a closed vocabulary, in the page's words; one the page does not know (the server's
 * vocabulary grew first) is left out.
 *
 * @param ctx - The wording context.
 * @param prefix - The vocabulary's keys, e.g. `feed.facts.priority`.
 * @param value - The member the server sent.
 * @param values - What its wording interpolates.
 */
function memberOf(
  ctx: WhenContext,
  prefix: string,
  value: unknown,
  values: Record<string, string> = {}
): Part {
  const member = text(value);
  return member ? ctx.t(`${prefix}.${member}`, { ...values, defaultValue: '' }) || null : null;
}

/** `part(value, write)`: the part written from a readable value, else nothing. */
function part<T>(value: T | null, write: (readable: T) => string): Part {
  return value === null ? null : write(value);
}

/** « 10:00–11:00 », or the start's hour alone when the end is unknown. */
function span(start: string, end: unknown, ctx: WhenContext): string {
  const to = text(end);
  return to ? `${hourOf(start, ctx)}–${hourOf(to, ctx)}` : hourOf(start, ctx);
}

const eventWhen: Wording = (values, ctx) => {
  const start = text(values.start);
  if (!start) return [];
  if (values.all_day === true) return [ctx.t('feed.facts.all_day', { day: dayWord(start, ctx) })];
  return [
    ctx.t('feed.when.day_at', { day: dayWord(start, ctx), hour: span(start, values.end, ctx) }),
  ];
};

const workboardEvent: Wording = (values, ctx) => {
  const who =
    text(values.actor_name) ??
    (values.actor === 'lia' ? ctx.t('feed.facts.lia') : ctx.t('feed.facts.someone'));
  const event = text(values.event);
  if (!event) return [who];
  const change =
    event === 'status_changed'
      ? memberOf(ctx, 'workboard.columns', values.to)
      : event === 'priority_changed'
        ? memberOf(ctx, 'workboard.priority', values.to)
        : null;
  const wording = ctx.t(eventLabelKey({ kind: event, payload: values }));
  return [who, change ? `${wording} → ${change}` : wording];
};

const healthDay: Wording = (values, ctx) => {
  const steps = count(values.steps);
  const versus = count(values.steps_vs_previous_pct);
  const heart = count(values.heart_rate);
  return [
    part(steps, value =>
      ctx.t('feed.facts.steps', {
        count: value,
        steps: formatNumber(value, ctx.language),
      })
    ),
    part(versus, value =>
      ctx.t(value >= 0 ? 'feed.facts.above_previous' : 'feed.facts.below_previous', {
        percent: formatNumber(Math.abs(value), ctx.language),
      })
    ),
    part(heart, value =>
      ctx.t('feed.facts.heart_rate', { bpm: formatNumber(Math.round(value), ctx.language) })
    ),
  ];
};

const WORDINGS: Readonly<Record<string, Wording>> = {
  mail: (values, ctx) => [
    text(values.sender),
    part(text(values.received_at), at =>
      ctx.t('feed.facts.received', { when: dayAndHour(at, ctx) })
    ),
    memberOf(ctx, 'feed.facts.priority', values.priority),
    part(text(values.deadline), day => ctx.t('feed.facts.deadline', { day: dayWord(day, ctx) })),
    values.reply_expected === true ? ctx.t('feed.facts.reply_expected') : null,
  ],
  event: eventWhen,
  task: (values, ctx) => [
    part(text(values.due), day => ctx.t('feed.facts.due', { day: dayWord(day, ctx) })),
    text(values.list),
  ],
  rings_at: (values, ctx) => [
    part(text(values.at), at => ctx.t('feed.facts.rings', { when: dayAndHour(at, ctx) })),
  ],
  birthday: (values, ctx) => [
    part(text(values.on), day => dayWord(day, ctx)),
    part(count(values.age), age => ctx.t('feed.facts.age', { count: age })),
  ],
  weather_day: (values, ctx) => [
    part(count(values.low_c), low =>
      ctx.t('feed.facts.temperatures', {
        low: formatNumber(Math.round(low), ctx.language),
        high: formatNumber(Math.round(count(values.high_c) ?? low), ctx.language),
      })
    ),
    part(count(values.rain_percent), rain =>
      ctx.t('feed.facts.rain', { percent: formatNumber(rain, ctx.language) })
    ),
  ],
  weather_warning: (values, ctx) => [
    memberOf(ctx, 'feed.facts.severity', text(values.severity)?.toLowerCase()),
    part(text(values.ends_at), end => ctx.t('feed.facts.until', { when: dayAndHour(end, ctx) })),
    text(values.source),
  ],
  weather_alert: (values, ctx) => [
    part(text(values.at), at => ctx.t('feed.facts.expected', { when: dayAndHour(at, ctx) })),
  ],
  tv: (values, ctx) => [
    text(values.channel),
    part(text(values.start), start =>
      ctx.t('feed.when.day_at', { day: dayWord(start, ctx), hour: span(start, values.stop, ctx) })
    ),
  ],
  cinema: (values, ctx) => {
    const genres = words(values.genres);
    return [
      part(text(values.released_on), day =>
        ctx.t('feed.facts.released', { day: dayWord(day, ctx) })
      ),
      part(count(values.rating), rating =>
        ctx.t('feed.facts.rating', { rating: formatNumber(rating, ctx.language, 1) })
      ),
      part(count(values.votes), votes =>
        ctx.t('feed.facts.votes', { count: votes, votes: formatNumber(votes, ctx.language) })
      ),
      genres.length > 0 ? formatList(genres, ctx.language) : null,
      part(text(values.original_title), title => ctx.t('feed.facts.original_title', { title })),
    ];
  },
  stream: (values, ctx) => [
    memberOf(ctx, 'feed.facts.work', values.kind),
    part(text(values.released_on), day => ctx.t('feed.facts.released', { day: dayWord(day, ctx) })),
  ],
  news: (values, ctx) => [text(values.source), memberOf(ctx, 'news.categories', values.category)],
  meeting_minutes: (values, ctx) => [
    part(count(values.duration_seconds), seconds =>
      ctx.t('feed.facts.minutes', { count: Math.max(1, Math.round(seconds / 60)) })
    ),
    part(count(values.participants), people =>
      people > 0 ? ctx.t('feed.facts.participants', { count: people }) : ''
    ),
    part(count(values.actions), actions =>
      actions > 0 ? ctx.t('feed.facts.actions', { count: actions }) : ''
    ),
  ],
  workboard_event: workboardEvent,
  health_day: healthDay,
  routine_outcome: (values, ctx) => [memberOf(ctx, 'feed.facts.outcome', values.outcome)],
  routine_next: (values, ctx) => [
    part(text(values.at), at => ctx.t('feed.facts.next_run', { when: dayAndHour(at, ctx) })),
  ],
  peer_image: (_values, ctx) => [ctx.t('feed.facts.peer_image')],
  peer_capability: (values, ctx) => [
    ctx.t(
      values.partial === true ? 'feed.facts.peer_capability_partial' : 'feed.facts.peer_capability',
      {
        name: text(values.name) ?? '',
      }
    ),
  ],
  peer_access: (values, ctx) => {
    const level = memberOf(ctx, 'feed.facts.access_level', values.level);
    return [level ? memberOf(ctx, 'feed.facts.peer_access', values.domain, { level }) : null];
  },
};

/**
 * @param card - A card of the feed.
 * @param ctx - The wording context.
 * @returns The parts its facts say, in order, the unreadable ones left out.
 */
export function cardFacts(card: FeedCard, ctx: WhenContext): string[] {
  return card.facts.flatMap(fact => {
    const wording = WORDINGS[fact.label_key];
    return wording ? wording(fact.values, ctx).filter((value): value is string => !!value) : [];
  });
}

/**
 * @param card - A card of the feed.
 * @param ctx - The wording context.
 * @returns Its title: its own words, else what its facts name, else its kind.
 */
export function cardTitle(card: FeedCard, ctx: WhenContext): string {
  if (card.title.trim()) return card.title;
  const values = card.facts[0]?.values ?? {};
  const day = text(values.on) ?? text(values.date);
  if (card.kind === 'health' && day) return ctx.t('feed.titles.health', { day: dayWord(day, ctx) });
  if (card.kind === 'weather' && day)
    return ctx.t('feed.titles.weather', { day: dayWord(day, ctx) });
  return ctx.t(`feed.kinds.${card.kind}`);
}

/**
 * What a card says of its item's state beside its kind, as badges: a mail answered (a durable
 * fact of the inbox analysis; an unknown answer is never « unanswered », ADR-379).
 *
 * @param card - A card of the feed.
 * @param ctx - The wording context.
 * @returns The badges' words, in order.
 */
export function cardBadges(card: FeedCard, ctx: WhenContext): string[] {
  const mail = card.kind === 'email' ? card.facts.find(fact => fact.label_key === 'mail') : null;
  return mail && text(mail.values.answered_at) ? [ctx.t('feed.badges.replied')] : [];
}

/**
 * What a card reserves about its own words, said under them: a News article whose title or lead
 * holds a figure its translation could not vouch for (ADR-402 (t)), in the News' own words.
 *
 * @param card - A card of the feed.
 * @param ctx - The wording context.
 * @returns The reserve, or null when nothing the card shows is in doubt.
 */
export function cardReserve(card: FeedCard, ctx: WhenContext): string | null {
  const news = card.facts.find(fact => fact.label_key === 'news');
  return news?.values.figures_to_check === true ? ctx.t('news.article.figures_to_check') : null;
}
