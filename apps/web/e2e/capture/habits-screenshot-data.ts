/**
 * The learned habits (ADR-214) in the public campaign: Alex's rhythm over four weeks, a week's
 * streak, three recurring requests LIA learned and two still under observation. Fictional and
 * typed by the panel's own contract.
 */
import type { Habit, HabitsOverview } from '../../src/types/habits';
import type { LandingProofRoute } from './landing-proof-data';

export const HABITS_NAMES = ['habits'] as const;

/** Mornings at the desk, a lunch dip, an evening return: one value per hour of the day. */
const WEEKDAY_BINS = [
  0, 0, 0, 0, 0, 0, 0.05, 0.35, 0.92, 0.88, 0.7, 0.62, 0.3, 0.42, 0.66, 0.6, 0.55, 0.48, 0.71, 0.64,
  0.3, 0.12, 0.04, 0,
];
/** Weekends start later and end outdoors. */
const WEEKEND_BINS = [
  0, 0, 0, 0, 0, 0, 0, 0, 0.12, 0.45, 0.68, 0.6, 0.35, 0.2, 0.25, 0.3, 0.22, 0.18, 0.3, 0.42, 0.35,
  0.15, 0.05, 0,
];

function recurring(
  id: string,
  domain: string,
  cadence: string,
  usualHour: number,
  partOfDay: string,
  intent: string,
  days: number,
  occurrences: number,
  weekday: number | null = null
): Habit {
  return {
    id,
    kind: 'recurring_request',
    key: domain,
    payload: {
      version: 2,
      domain,
      cadence,
      weekday,
      usual_hour: usualHour,
      prefill_hour: usualHour - 0.25,
      part_of_day: partOfDay,
      distinct_days: days,
      active_days: 24,
      occurrences,
      at_automation_bar: true,
      last_day: '2026-10-12',
      usual_intent: intent,
    },
    status: 'active',
    positive_signals: 5,
    negative_signals: 0,
    last_observed_at: '2026-10-12T06:40:00Z',
    created_at: '2026-09-21T02:15:00Z',
  };
}

export const HABITS_OVERVIEW: HabitsOverview = {
  habits_enabled: true,
  profile: {
    computed_at: '2026-10-12T02:15:00Z',
    weekday: {
      verdict: 'windows',
      windows: [
        { start_hour: 8, end_hour: 11, presence: 0.86 },
        { start_hour: 18, end_hour: 20, presence: 0.67 },
      ],
      n_eff: 19.6,
      required_n_eff: 8,
      effective_presence_min: 0.55,
      bin_presence: WEEKDAY_BINS,
    },
    weekend: {
      verdict: 'windows',
      windows: [{ start_hour: 10, end_hour: 12, presence: 0.64 }],
      n_eff: 7.4,
      required_n_eff: 4,
      effective_presence_min: 0.58,
      bin_presence: WEEKEND_BINS,
    },
    active_days_fraction: 0.86,
    sparse: false,
  },
  streak: { current: 9, longest: 21, milestone_reached: 7, next_milestone: 14 },
  habits: [
    recurring(
      '00000000-0000-4000-8000-0000000000b1',
      'email',
      'weekdays',
      8.5,
      'morning',
      'search',
      18,
      21
    ),
    recurring(
      '00000000-0000-4000-8000-0000000000b2',
      'event',
      'weekdays',
      9.25,
      'morning',
      'list',
      16,
      17
    ),
    recurring(
      '00000000-0000-4000-8000-0000000000b3',
      'weather',
      'weekdays',
      7.75,
      'morning',
      'detail',
      12,
      12
    ),
    recurring(
      '00000000-0000-4000-8000-0000000000b4',
      'task',
      'weekly',
      17,
      'evening',
      'list',
      4,
      4,
      // Friday: the payload counts weekdays from Monday = 0.
      4
    ),
  ],
  candidates: [
    { key: 'place+route', observed_days: 3, required_days: 4, origin: 'live' },
    { key: 'contact', observed_days: 2, required_days: 4, origin: 'seed' },
  ],
  candidates_more: 0,
  chat_suggestions_enabled: true,
};

export function habitsScreenshotRoutes(): LandingProofRoute[] {
  return [{ url: { regex: '\\/api\\/v1\\/habits(?:\\?.*)?$' }, json: HABITS_OVERVIEW }];
}
