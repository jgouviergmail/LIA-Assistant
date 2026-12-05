/**
 * The jobs' agenda (ADR-046 amendment 2026-12-04): what an administrator reads.
 *
 * - an agenda reads by the next run, soonest first; a job with none (paused)
 *   comes last — instants compared as instants, whatever offset they carry;
 * - a cadence is said in words: an interval in its largest whole unit, a daily
 *   or weekly cron at its time in the scheduler's zone, any other cron by its
 *   expression, a one-off by its instant; a jitter says how late a run may be;
 * - « when » is relative to now, in the app's language, and a run already due
 *   is said due, never « three seconds ago ».
 */
import { describe, expect, it } from 'vitest';

import type { TextTranslationOptions, TextTranslator } from '@/i18n/types';
import { agendaOrder, cadenceText, nextRunRelative, type AgendaJob } from '@/lib/scheduler-agenda';

/** A translator that spells the key and its values, so the test reads the choice made. */
const t: TextTranslator = (key: string, options?: TextTranslationOptions) =>
  options ? `${key}(${JSON.stringify(options)})` : key;

const CADENCE = 'settings.admin.scheduler.cadence';
const IN_EN = { t, lng: 'en', schedulerZone: 'UTC', readerZone: 'UTC' } as const;
const IN_FR = { ...IN_EN, lng: 'fr' } as const;

function job(over: Partial<AgendaJob>): AgendaJob {
  return {
    id: 'a_job',
    trigger: 'interval',
    interval_seconds: 300,
    jitter_seconds: null,
    cron: null,
    run_at: null,
    next_run_at: null,
    ...over,
  };
}

const CRON = {
  year: '*',
  month: '*',
  day: '*',
  week: '*',
  day_of_week: '*',
  hour: '3',
  minute: '0',
  second: '0',
};

describe('agendaOrder', () => {
  it('reads soonest first, as instants, and puts the jobs with no next run last', () => {
    const ordered = agendaOrder([
      job({ id: 'paused' }),
      job({ id: 'later', next_run_at: '2026-12-04T13:00:00+01:00' }),
      job({ id: 'sooner', next_run_at: '2026-12-04T11:30:00Z' }),
      job({ id: 'another_paused' }),
    ]);

    // 13:00+01:00 is 12:00Z: after 11:30Z, though « 13 » sorts before nothing as text.
    expect(ordered.map(entry => entry.id)).toEqual(['sooner', 'later', 'another_paused', 'paused']);
  });
});

describe('cadenceText', () => {
  it.each([
    [45, `${CADENCE}.every_seconds({"count":45})`],
    [300, `${CADENCE}.every_minutes({"count":5})`],
    [5400, `${CADENCE}.every_minutes({"count":90})`],
    [7200, `${CADENCE}.every_hours({"count":2})`],
    [86400, `${CADENCE}.every_days({"count":1})`],
  ])('says an interval of %i s in its largest whole unit', (seconds, said) => {
    expect(cadenceText(job({ interval_seconds: seconds }), IN_EN)).toBe(said);
  });

  it('adds how late a jittered run may be', () => {
    expect(cadenceText(job({ interval_seconds: 300, jitter_seconds: 45 }), IN_EN)).toBe(
      `${CADENCE}.every_minutes({"count":5}) · ${CADENCE}.jitter({"count":45})`
    );
  });

  it('says a daily and a weekly cron at their time, in the scheduler zone', () => {
    const daily = cadenceText(job({ trigger: 'cron', cron: CRON }), IN_FR);
    expect(daily).toBe(`${CADENCE}.daily({"time":"03:00","timezone":"UTC"})`);

    const weekly = cadenceText(
      job({ trigger: 'cron', cron: { ...CRON, day_of_week: 'sun' } }),
      IN_FR
    );
    expect(weekly).toBe(`${CADENCE}.weekly({"day":"dimanche","time":"03:00","timezone":"UTC"})`);
  });

  it('reads APScheduler day numbers from Monday, as the scheduler does', () => {
    const weekly = cadenceText(
      job({ trigger: 'cron', cron: { ...CRON, day_of_week: '0' } }),
      IN_EN
    );
    expect(weekly).toContain('"day":"Monday"');
  });

  it('says any other cron by its expression, never a sentence it would get wrong', () => {
    const every_six_hours = cadenceText(
      job({ trigger: 'cron', cron: { ...CRON, hour: '*/6' } }),
      IN_EN
    );
    expect(every_six_hours).toBe(`${CADENCE}.cron({"expression":"0 */6 * * *","timezone":"UTC"})`);
  });

  it('says a one-off job by its instant, and an unknown trigger as such', () => {
    const spoken: TextTranslator = (key: string, options?: TextTranslationOptions) =>
      `${key}|${String(options?.when ?? '')}`;
    const once = cadenceText(job({ trigger: 'date', run_at: '2030-01-01T06:00:00Z' }), {
      ...IN_EN,
      t: spoken,
      readerZone: 'Asia/Tokyo',
    });
    // The instant is the reader's: 06:00 UTC is 3 PM in Tokyo.
    expect(once.startsWith(`${CADENCE}.once|`)).toBe(true);
    expect(once).toContain('2030');
    expect(once).toContain('3:00');
    expect(cadenceText(job({ trigger: 'other' }), IN_EN)).toBe(`${CADENCE}.other`);
  });
});

describe('nextRunRelative', () => {
  const now = new Date('2026-12-04T12:00:00Z');

  it('says a coming run relative to now, in the app language', () => {
    expect(nextRunRelative('2026-12-04T12:05:00Z', now, 'en')).toBe('in 5 minutes');
    expect(nextRunRelative('2026-12-04T15:00:00Z', now, 'fr')).toBe('dans 3 heures');
  });

  it('says nothing relative of a run already due', () => {
    expect(nextRunRelative('2026-12-04T11:59:57Z', now, 'en')).toBeNull();
  });
});
