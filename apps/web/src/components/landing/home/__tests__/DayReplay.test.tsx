/**
 * « Du matin au soir » (owner's direction of 2026-12-19): three days a visitor recognises, four
 * moments each, replayed like the application looks. Keyboard tabs, every sentence present in
 * the page (search engines and AI assistants read it), a pause, and a still version.
 */

import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { DAY_MOMENT_MS, DayReplay, type ReplayDay } from '../DayReplay';

function moment(day: string, index: number) {
  return {
    time: `${8 + index * 4} h`,
    kind: 'brief' as const,
    initiative: index % 2 === 0 ? ('lia' as const) : ('person' as const),
    caption: `${day} caption ${index}`,
    ask: index % 2 === 0 ? null : `${day} ask ${index}`,
    answer: `${day} answer ${index}`,
    cardTitle: `${day} card ${index}`,
    cardLines: [`${day} line ${index}`],
    actions: [],
    cost: '0,002 €',
  };
}

const DAYS: ReplayDay[] = ['work', 'family', 'personal'].map(id => ({
  id: id as ReplayDay['id'],
  label: `${id} label`,
  moments: [0, 1, 2, 3].map(index => moment(id, index)),
}));

const LABELS = { play: 'Lecture', pause: 'Pause', note: 'Scènes illustrées, données fictives.' };

function mockStill(still: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: still && query.includes('prefers-reduced-motion'),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }))
  );
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('DayReplay', () => {
  it('offers the three days as keyboard tabs', () => {
    mockStill(false);
    render(<DayReplay days={DAYS} labels={LABELS} />);

    const tabs = screen.getAllByRole('tab');
    expect(tabs.map(tab => tab.textContent)).toEqual([
      'work label',
      'family label',
      'personal label',
    ]);
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');

    tabs[0].focus();
    fireEvent.keyDown(tabs[0], { key: 'ArrowRight' });

    expect(screen.getAllByRole('tab')[1]).toHaveAttribute('aria-selected', 'true');
    expect(screen.getAllByRole('tab')[1]).toHaveFocus();
    fireEvent.keyDown(screen.getAllByRole('tab')[1], { key: 'ArrowLeft' });
    expect(screen.getAllByRole('tab')[0]).toHaveAttribute('aria-selected', 'true');
  });

  it('keeps every sentence of every day in the page', () => {
    mockStill(false);
    const { container } = render(<DayReplay days={DAYS} labels={LABELS} />);

    for (const day of DAYS) {
      for (const step of day.moments) {
        expect(container.textContent).toContain(step.caption);
      }
    }
  });

  it('shows the chosen day and hides the others', () => {
    mockStill(false);
    render(<DayReplay days={DAYS} labels={LABELS} />);

    fireEvent.click(screen.getByRole('tab', { name: 'family label' }));

    const panel = screen.getByRole('tabpanel');
    expect(within(panel).getByText('family caption 0')).toBeInTheDocument();
    expect(screen.getByText('work caption 0').closest('[role="tabpanel"]')).toHaveAttribute(
      'hidden'
    );
  });

  it('moves to the next moment on its own, and stops on pause', () => {
    mockStill(false);
    render(<DayReplay days={DAYS} labels={LABELS} />);

    const current = () =>
      within(screen.getByRole('tabpanel'))
        .getAllByRole('button', { name: /caption/ })
        .findIndex(button => button.getAttribute('aria-current') === 'step');

    expect(current()).toBe(0);
    act(() => {
      vi.advanceTimersByTime(DAY_MOMENT_MS);
    });
    expect(current()).toBe(1);

    fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
    act(() => {
      vi.advanceTimersByTime(DAY_MOMENT_MS * 3);
    });
    expect(current()).toBe(1);
    expect(screen.getByRole('button', { name: 'Lecture' })).toBeInTheDocument();
  });

  it('lays the four moments out at once for a visitor who asked for less motion', () => {
    mockStill(true);
    render(<DayReplay days={DAYS} labels={LABELS} />);

    const panel = screen.getByRole('tabpanel');
    expect(within(panel).getAllByTestId('replay-scene')).toHaveLength(4);
    expect(screen.queryByRole('button', { name: 'Pause' })).toBeNull();
  });

  it('says that the scenes are illustrations', () => {
    mockStill(false);
    render(<DayReplay days={DAYS} labels={LABELS} />);

    expect(screen.getByText('Scènes illustrées, données fictives.')).toBeInTheDocument();
  });
});
