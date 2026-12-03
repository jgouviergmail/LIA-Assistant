/** Dated offers never survive their deadline or change the typed navigation target. */
import { act, fireEvent } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { StreamTonightBlock } from '../StreamTonightBlock';
import { streamWork } from './stream-fixtures';
import type { StreamTonight } from '@/types/media-stream';

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { timezone: 'Europe/Paris' } }) }));

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'en' } }),
}));

function selection(own: Partial<StreamTonight> = {}): StreamTonight {
  return {
    state: 'used',
    complete: false,
    fresh_until: '2026-12-01T10:00:01Z',
    picks: ['movie', 'tv'].map(kind => ({
      work: streamWork(kind === 'tv' ? 'tv' : 'movie'),
      source: 'kept',
      reason: null,
    })),
    ...own,
  };
}
afterEach(() => vi.useRealTimers());

describe('shared Stream suggestions', () => {
  it('links each typed work to its own country and labels a partial read', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-01T10:00:00Z'));
    const data = selection();
    for (const pick of data.picks) {
      if (pick.work.availability) pick.work.availability.country = 'IT';
    }
    renderWithProviders(<StreamTonightBlock data={data} country="IT" />);
    const film = screen.getByRole('link', { name: /Film Forty Two/ });
    const series = screen.getByRole('link', { name: /Series Forty Two/ });
    expect(film.getAttribute('href')).toContain('kind=movie');
    expect(series.getAttribute('href')).toContain('kind=tv');
    expect(series.getAttribute('href')).toContain('country=IT');
    expect(screen.getByText('media.stream.tonight.partial')).toBeInTheDocument();
  });

  it('expires exactly, hands focus to the Stream link and never revives on clock rollback', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-01T10:00:00Z'));
    const open = vi.fn();
    renderWithProviders(<StreamTonightBlock data={selection()} country="FR" onOpenWork={open} />);
    const film = screen.getByRole('button', { name: /Film Forty Two/ });
    fireEvent.click(film);
    expect(open).toHaveBeenCalledWith({ kind: 'movie', tmdb_id: 42 }, 'FR');
    film.focus();
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.queryByRole('button', { name: /Film Forty Two/ })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'media.stream.tonight.open' })).toHaveFocus();
    expect(screen.getByText('media.stream.tonight.stale')).toBeInTheDocument();
    vi.setSystemTime(new Date('2026-12-01T09:00:00Z'));
    act(() => window.dispatchEvent(new Event('focus')));
    expect(screen.queryByRole('button', { name: /Film Forty Two/ })).not.toBeInTheDocument();
  });

  it.each(['not_prepared', 'unavailable', 'empty', 'stale'] as const)(
    'states %s without provider preparation or a paid action',
    state => {
      vi.useFakeTimers();
      vi.setSystemTime(new Date('2026-12-01T10:00:00Z'));
      renderWithProviders(
        <StreamTonightBlock data={selection({ state, picks: [] })} country="FR" />
      );
      expect(screen.getByText(`media.stream.tonight.${state}`)).toBeInTheDocument();
      expect(screen.queryByRole('button')).not.toBeInTheDocument();
    }
  );
});
