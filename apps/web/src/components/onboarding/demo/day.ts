/**
 * The day of the tour: one notice per kind of message LIA sends on its own.
 *
 * The kinds are the application's (`lib/notifications/events.ts`), and a notice
 * is shown only where the instance offers its kind: a reminder is always sent,
 * an initiative and an interest only where the operator left them on. The
 * verdicts under a notice are the chat's own, by the kind of feedback it takes.
 * The notices are written in advance; nothing is sent, nothing is recorded.
 */
import type { ProactiveFeedbackKind } from '@/components/chat/ProactiveFeedbackButtons';
import { notificationEventOffered, type NotificationEvent } from '@/lib/notifications/events';
import type { AppConfig } from '@/types/app-config';

export const DAY_MOMENTS = ['morning', 'noon', 'evening'] as const;

export type DayMoment = (typeof DAY_MOMENTS)[number];

export interface DayNotice {
  /** The kind of message: its name and its glyph are the application's. */
  event: NotificationEvent;
  moment: DayMoment;
  /** The feedback the chat takes on this kind, or null where it takes none. */
  feedback: ProactiveFeedbackKind | null;
}

export const DAY_NOTICES: readonly DayNotice[] = [
  { event: 'heartbeat', moment: 'morning', feedback: 'heartbeat' },
  { event: 'interest', moment: 'noon', feedback: 'interest' },
  { event: 'reminder', moment: 'evening', feedback: null },
];

/**
 * @param config - The instance's answer, or null while it has not answered.
 * @param superuser - Whether the account administers the instance.
 * @returns The notices of the kinds this instance sends this account, in the order of the day.
 */
export function offeredNotices(config: AppConfig | null, superuser: boolean): readonly DayNotice[] {
  return DAY_NOTICES.filter(notice => notificationEventOffered(notice.event, config, superuser));
}
