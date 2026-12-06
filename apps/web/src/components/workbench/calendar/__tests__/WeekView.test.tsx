/**
 * The Day and Week views open on the hour of « now » and today's column when today is shown,
 * come back to them when the view is brought to a range holding today, and keep the hour the
 * person scrolled to on another range (owner request 2026-12-05). The hours stand in a column
 * pinned to the grid's left edge; a browser proves the geometry (`workbench-calendar.spec.ts`).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '@/__tests__/test-utils';

vi.mock('next/navigation', () => ({
  usePathname: () => '/en/dashboard/tools/calendar',
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

import { HOUR_PX, WeekView, type WeekViewProps } from '../WeekView';

// A Thursday at 15:20 in Paris (UTC+1 in December).
const NOW = new Date('2026-12-03T14:20:00Z');
const THIS_WEEK = [
  '2026-11-30',
  '2026-12-01',
  '2026-12-02',
  '2026-12-03',
  '2026-12-04',
  '2026-12-05',
  '2026-12-06',
];
const NEXT_WEEK = THIS_WEEK.map(day => {
  const date = new Date(`${day}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + 7);
  return date.toISOString().slice(0, 10);
});

function props(days: readonly string[]): WeekViewProps {
  return {
    lng: 'en',
    days,
    today: '2026-12-03',
    zone: 'Europe/Paris',
    events: [],
    openId: null,
    hrefOf: event => `/event/${event.id}`,
    agendaHref: day => `/agenda/${day}`,
    linkRef: vi.fn(),
  };
}

let scrolled: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  scrolled = vi.spyOn(Element.prototype, 'scrollTop', 'set');
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('WeekView — where it opens (owner request 2026-12-05)', () => {
  it('opens on the hour before « now » when today is shown', () => {
    renderWithProviders(<WeekView {...props(THIS_WEEK)} />);

    expect(scrolled).toHaveBeenLastCalledWith(14 * HOUR_PX);
  });

  it('opens on the morning when today is not shown', () => {
    renderWithProviders(<WeekView {...props(NEXT_WEEK)} />);

    expect(scrolled).toHaveBeenLastCalledWith(7 * HOUR_PX);
  });

  it('keeps the hour of another week, and comes back to « now » on today’s', () => {
    const view = renderWithProviders(<WeekView {...props(THIS_WEEK)} />);
    expect(scrolled).toHaveBeenCalledTimes(1);

    view.rerender(<WeekView {...props(NEXT_WEEK)} />);
    expect(scrolled).toHaveBeenCalledTimes(1);

    view.rerender(<WeekView {...props(THIS_WEEK)} />);
    expect(scrolled).toHaveBeenCalledTimes(2);
    expect(scrolled).toHaveBeenLastCalledWith(14 * HOUR_PX);
  });

  it('pins the hours, and the corners above them, to the grid’s left edge', () => {
    const { container } = renderWithProviders(<WeekView {...props(THIS_WEEK)} />);

    for (const pinned of ['[data-hours]', '[data-band-corner]']) {
      expect(container.querySelector(pinned)?.className).toMatch(/(^|\s)sticky left-0 bg-card/);
    }
  });
});
