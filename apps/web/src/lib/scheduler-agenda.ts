/**
 * The jobs' agenda the scheduler's leader publishes (ADR-046 amendment 2026-12-04):
 * its wire contract, the order an agenda reads in, and each job's cadence in words.
 *
 * The API publishes facts — a trigger's kind, its period, its cron fields, its
 * next run as the leader's running scheduler holds it — and this module says
 * them in the app's language. A cron it cannot say exactly is shown by its
 * expression: a sentence that approximates a schedule would mislead the one
 * person reading it to know when a job runs.
 */

import { getIntlLocale, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate } from '@/lib/format';

export type AgendaTrigger = 'interval' | 'cron' | 'date' | 'other';

/** A cron trigger's fields, each as the expression APScheduler holds (`*` = every). */
export interface AgendaCron {
  year: string;
  month: string;
  day: string;
  week: string;
  day_of_week: string;
  hour: string;
  minute: string;
  second: string;
}

export interface AgendaJob {
  id: string;
  trigger: AgendaTrigger;
  interval_seconds: number | null;
  jitter_seconds: number | null;
  cron: AgendaCron | null;
  run_at: string | null;
  /** When the leader's scheduler runs it next; null for a paused job. */
  next_run_at: string | null;
}

export interface SchedulerAgenda {
  published_at: string;
  /** The scheduler's timezone: the cron fields read in it. */
  timezone: string;
  jobs: AgendaJob[];
}

export interface SchedulerAgendaResponse {
  /** Null when no leader published within the snapshot's lifetime. */
  agenda: SchedulerAgenda | null;
  publish_interval_seconds: number;
}

const CADENCE = 'settings.admin.scheduler.cadence';

/** The units an interval is said in, largest first: the first that divides it wins. */
const INTERVAL_UNITS = [
  { seconds: 86_400, key: 'every_days' },
  { seconds: 3_600, key: 'every_hours' },
  { seconds: 60, key: 'every_minutes' },
  { seconds: 1, key: 'every_seconds' },
] as const;

/** APScheduler's day-of-week names, Monday first — its numbers count from Monday too. */
const CRON_DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const;

/** A Monday, in UTC: the day names are read from it, day after day. */
const A_MONDAY = Date.UTC(2024, 0, 1);

const WHOLE = /^\d+$/;

/**
 * An agenda reads by the next run: soonest first, compared as instants (two
 * offsets would sort wrong as text); a job with none — paused — comes last,
 * and ties fall to the id so the order never shuffles between reads.
 */
export function agendaOrder(jobs: readonly AgendaJob[]): AgendaJob[] {
  const instant = (job: AgendaJob): number =>
    job.next_run_at === null ? Number.POSITIVE_INFINITY : Date.parse(job.next_run_at);
  return [...jobs].sort((a, b) => instant(a) - instant(b) || a.id.localeCompare(b.id));
}

function intervalText(seconds: number, t: TextTranslator): string {
  const unit = INTERVAL_UNITS.find(candidate => seconds % candidate.seconds === 0);
  const chosen = unit ?? INTERVAL_UNITS[INTERVAL_UNITS.length - 1];
  return t(`${CADENCE}.${chosen.key}`, { count: seconds / chosen.seconds });
}

/** A day-of-week field naming ONE day, as its index from Monday; null otherwise. */
function singleDay(field: string): number | null {
  const named = CRON_DAYS.indexOf(field as (typeof CRON_DAYS)[number]);
  if (named >= 0) return named;
  if (WHOLE.test(field) && Number(field) <= 6) return Number(field);
  return null;
}

/** A cron said as a sentence where it is one, else by its own expression. */
function cronText(cron: AgendaCron, t: TextTranslator, lng: Language, timezone: string): string {
  const everyDay = cron.year === '*' && cron.month === '*' && cron.day === '*' && cron.week === '*';
  const atOneTime = WHOLE.test(cron.hour) && WHOLE.test(cron.minute) && cron.second === '0';
  if (everyDay && atOneTime) {
    const locale = getIntlLocale(lng);
    const time = new Intl.DateTimeFormat(locale, {
      hour: '2-digit',
      minute: '2-digit',
      timeZone: 'UTC',
    }).format(Date.UTC(2024, 0, 1, Number(cron.hour), Number(cron.minute)));
    if (cron.day_of_week === '*') return t(`${CADENCE}.daily`, { time, timezone });
    const day = singleDay(cron.day_of_week);
    if (day !== null) {
      const name = new Intl.DateTimeFormat(locale, { weekday: 'long', timeZone: 'UTC' }).format(
        A_MONDAY + day * 86_400_000
      );
      return t(`${CADENCE}.weekly`, { day: name, time, timezone });
    }
  }
  const expression = [cron.minute, cron.hour, cron.day, cron.month, cron.day_of_week].join(' ');
  return t(`${CADENCE}.cron`, { expression, timezone });
}

/** What a cadence is said with: the app's words, and the two zones it involves. */
export interface CadenceContext {
  t: TextTranslator;
  lng: Language;
  /** The scheduler's timezone: a cron's fields are read in it, and say so. */
  schedulerZone: string;
  /** The reader's timezone: an instant is shown in it. */
  readerZone: string;
}

/**
 * A job's cadence in words, with how late a jittered run may be.
 *
 * Args:
 *   job: The published job.
 *   context: The translator, the language and the two zones.
 */
export function cadenceText(job: AgendaJob, context: CadenceContext): string {
  const { t, lng } = context;
  let said: string;
  if (job.trigger === 'interval' && job.interval_seconds !== null) {
    said = intervalText(job.interval_seconds, t);
  } else if (job.trigger === 'cron' && job.cron !== null) {
    said = cronText(job.cron, t, lng, context.schedulerZone);
  } else if (job.trigger === 'date' && job.run_at !== null) {
    return t(`${CADENCE}.once`, {
      when: formatDate(job.run_at, lng, {
        dateStyle: 'medium',
        timeStyle: 'short',
        timeZone: context.readerZone,
      }),
    });
  } else {
    return t(`${CADENCE}.other`);
  }
  return job.jitter_seconds
    ? `${said} · ${t(`${CADENCE}.jitter`, { count: job.jitter_seconds })}`
    : said;
}

/** The relative units a coming run is said in, largest first. */
const RELATIVE_UNITS = [
  { seconds: 86_400, unit: 'day' },
  { seconds: 3_600, unit: 'hour' },
  { seconds: 60, unit: 'minute' },
  { seconds: 1, unit: 'second' },
] as const;

/**
 * When a coming run is, relative to now (« in 5 minutes »); null for a run
 * already due — a snapshot read a little after it was written holds runs that
 * have just started, and « three seconds ago » would read as a next run past.
 */
export function nextRunRelative(nextRunAt: string, now: Date, lng: Language): string | null {
  const seconds = Math.round((Date.parse(nextRunAt) - now.getTime()) / 1000);
  if (seconds <= 0) return null;
  const chosen =
    RELATIVE_UNITS.find(candidate => seconds >= candidate.seconds) ??
    RELATIVE_UNITS[RELATIVE_UNITS.length - 1];
  return new Intl.RelativeTimeFormat(getIntlLocale(lng), { numeric: 'auto' }).format(
    Math.round(seconds / chosen.seconds),
    chosen.unit
  );
}
