/**
 * The notifications hub in the public campaign: every family's count, and LIA's own initiatives
 * of the last three days opened (proactive notifications, ADR-261/281). Fictional and shaped as
 * the hub reads them.
 *
 * These read models live beside account-bound hooks; the isolated capture compile has no React,
 * so the mirrors below hold the exact wire fields the hub reads (`useHubCounts`,
 * `useHeartbeatHistory`), as `e2e/fixtures/notifications.ts` does.
 */
import type { LandingProofRoute } from './landing-proof-data';

export const NOTIFICATIONS_NAMES = ['notifications'] as const;

interface HubCounts {
  peer_messages: number | null;
  proactive: number | null;
  interests: number | null;
  reminders: number | null;
  scheduled: number | null;
  offers: number | null;
  workboard: number | null;
  discussions?: number | null;
  sms?: number | null;
  weather_alerts?: number | null;
}
interface HeartbeatNotification {
  id: string;
  created_at: string;
  content: string;
  sources_used: string[];
  priority: string;
  user_feedback: string | null;
  trigger?: 'tick' | 'push' | 'moment';
}

const COUNTS: HubCounts = {
  peer_messages: 3,
  proactive: 6,
  interests: 2,
  reminders: 4,
  scheduled: 8,
  offers: 1,
  workboard: 2,
  discussions: 1,
  sms: 5,
  weather_alerts: 1,
};

const id = (index: number) => `00000000-0000-4000-8000-0000000000c${index}`;

/** The mirror of a waiting reminder (`PendingRemindersList`). */
interface PendingReminder {
  id: string;
  content: string;
  trigger_at: string;
}

/** What is still to come, soonest first. */
const REMINDERS: PendingReminder[] = [
  {
    id: id(7),
    content: 'Bring the notebook to the design review',
    trigger_at: '2026-10-12T07:45:00Z',
  },
  { id: id(8), content: 'Send Sam a birthday message', trigger_at: '2026-10-12T10:00:00Z' },
  {
    id: id(9),
    content: 'Call Studio North if they have not answered',
    trigger_at: '2026-10-12T14:00:00Z',
  },
  {
    id: '00000000-0000-4000-8000-0000000000ca',
    content: 'Charge the camera battery for Saturday’s workshop',
    trigger_at: '2026-10-16T18:00:00Z',
  },
];

/** What LIA said on its own, newest first: each one a fact it read, and why now. */
const PROACTIVE: HeartbeatNotification[] = [
  {
    id: id(1),
    created_at: '2026-10-12T07:20:00Z',
    content:
      'Your design review starts at 10:00. The annotated prototype and Morgan’s three questions are ready in the Atlas space.',
    sources_used: ['ANTICIPATED_MOMENT', 'UPCOMING_CALENDAR_EVENTS'],
    priority: 'high',
    user_feedback: 'thumbs_up',
    trigger: 'moment',
  },
  {
    id: id(2),
    created_at: '2026-10-12T06:45:00Z',
    content:
      'Studio North moved the delivery to 22 October and holds the slot until 17:00 today. Shall I draft your answer?',
    sources_used: ['UNREAD_EMAILS', 'OPEN_LOOPS'],
    priority: 'high',
    user_feedback: null,
    trigger: 'push',
  },
  {
    id: id(3),
    created_at: '2026-10-12T06:00:00Z',
    content: 'It is Sam’s birthday today: a short message before the review would be welcome.',
    sources_used: ['UPCOMING_BIRTHDAYS'],
    priority: 'medium',
    user_feedback: 'thumbs_up',
    trigger: 'tick',
  },
  {
    id: id(4),
    created_at: '2026-10-12T05:30:00Z',
    content:
      'Thunderstorms from 15:00: leave the bike at home; the 14:30 check-in can stay online.',
    sources_used: ['WEATHER_CHANGES', 'UPCOMING_CALENDAR_EVENTS'],
    priority: 'medium',
    user_feedback: 'thumbs_up',
    trigger: 'tick',
  },
  {
    id: id(5),
    created_at: '2026-10-11T16:00:00Z',
    content: 'Three Atlas tasks are due tomorrow; the supplier’s date comes first.',
    sources_used: ['PENDING_TASKS'],
    priority: 'low',
    user_feedback: null,
    trigger: 'tick',
  },
  {
    id: id(6),
    created_at: '2026-10-10T15:00:00Z',
    content:
      'Friday’s review left one commitment open: confirm the delivery date with Studio North.',
    sources_used: ['OPEN_LOOPS', 'WORKBOARD'],
    priority: 'low',
    user_feedback: 'thumbs_up',
    trigger: 'tick',
  },
];

export function notificationsScreenshotRoutes(): LandingProofRoute[] {
  return [
    { url: '**/api/v1/notifications/hub-counts', json: COUNTS },
    {
      url: { regex: '\\/api\\/v1\\/heartbeat\\/history(?:\\?.*)?$' },
      json: { notifications: PROACTIVE, total: PROACTIVE.length },
    },
    {
      url: { regex: '\\/api\\/v1\\/reminders(?:\\?.*)?$' },
      json: { reminders: REMINDERS, total: REMINDERS.length },
    },
  ];
}
