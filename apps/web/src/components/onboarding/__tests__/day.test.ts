/**
 * The day of the tour shows one notice per kind of message the application
 * sends — and only the kinds THIS instance sends: a reminder always, an
 * initiative and an interest where they are offered.
 */
import { describe, expect, it } from 'vitest';

import { proactiveVerdictsOf } from '@/components/chat/ProactiveFeedbackButtons';
import { isNotificationEvent } from '@/lib/notifications/events';

import { DAY_NOTICES, offeredNotices } from '../demo/day';
import { configWith } from './tour-test-kit';

const events = (notices: readonly { event: string }[]) => notices.map(notice => notice.event);

describe('the notices of the day', () => {
  it('are kinds of message the application knows, in the order of the day', () => {
    for (const notice of DAY_NOTICES) expect(isNotificationEvent(notice.event)).toBe(true);
    expect(DAY_NOTICES.map(notice => notice.moment)).toEqual(['morning', 'noon', 'evening']);
  });

  it('ask for a verdict only where the chat asks for one', () => {
    for (const notice of DAY_NOTICES) {
      if (notice.feedback === null) expect(notice.event).toBe('reminder');
      else expect(proactiveVerdictsOf(notice.feedback).length).toBeGreaterThan(0);
    }
  });

  it('are all shown where the instance sends them all', () => {
    expect(events(offeredNotices(configWith(), false))).toEqual([
      'heartbeat',
      'interest',
      'reminder',
    ]);
  });

  it.each([
    [{ heartbeat: false }, ['interest', 'reminder']],
    [{ interests: false }, ['heartbeat', 'reminder']],
    [{ heartbeat: false, interests: false }, ['reminder']],
  ])('leave out what the instance switched off (%j)', (capabilities, expected) => {
    expect(events(offeredNotices(configWith(capabilities), false))).toEqual(expected);
  });

  it('are never none: a reminder is always sent, whatever the instance has answered', () => {
    expect(events(offeredNotices(null, false))).toEqual(['reminder']);
  });
});
