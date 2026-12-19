/**
 * « Films of the director » (ADR-401 amendment 2026-12-17): a fold closed on arrival, its first
 * opening reads, it folds again and reopens on what was read; each maker's works the latest first
 * on the section's shelf, the work shown marked and opening nothing, the others opening their own
 * sheet; the rest drawn on a press; what TMDB could not read, a cut and a failed read said.
 */
import { screen } from '@testing-library/react';
import type { UserEvent } from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '@/__tests__/test-utils';
import type { Maker, MakerWork, WorkMakers as Answer } from '@/lib/media/makers';

const port = vi.hoisted(() => ({
  asked: [] as boolean[],
  data: undefined as Answer | undefined,
  loading: false,
  error: null as Error | null,
  refetch: vi.fn(async () => undefined),
}));

vi.mock('@/hooks/useWorkMakers', () => ({
  useWorkMakers: (_work: unknown, _country: unknown, asked: boolean) => {
    port.asked.push(asked);
    return {
      // As `useApiQuery`: the data on hand outlives its request, `loading` says it is not the
      // current request's answer yet.
      data: port.data,
      loading: asked && port.loading,
      refreshing: false,
      error: asked ? port.error : null,
      refetch: port.refetch,
    };
  },
}));

import { MediaOpenerContext, type MediaOpener } from '../media-opener';
import { FIRST_WORKS_SHOWN, WorkMakers } from '../WorkMakers';

function work(tmdbId: number, over: Partial<MakerWork> = {}): MakerWork {
  return {
    kind: 'movie',
    tmdb_id: tmdbId,
    title: `Work ${tmdbId}`,
    release_date: '2016-11-10',
    genres: ['Science-fiction'],
    poster_url: `/api/v1/media/images/tmdb-w342-${tmdbId}.jpg`,
    role: 'director',
    current: false,
    ...over,
  };
}

function maker(over: Partial<Maker> = {}): Maker {
  return {
    tmdb_id: 1,
    name: 'Jane Doe',
    role: 'director',
    photo_url: null,
    status: 'used',
    works: [work(10, { current: true }), work(11), work(12, { kind: 'tv', release_date: null })],
    total: 3,
    truncated: false,
    ...over,
  };
}

function sheet(opener: MediaOpener | null, tmdbId = 10) {
  return (
    <MediaOpenerContext.Provider value={opener}>
      <WorkMakers
        work={{ kind: 'movie', tmdb_id: tmdbId }}
        country={null}
        role="director"
        count={1}
      />
    </MediaOpenerContext.Provider>
  );
}

function draw(opener: MediaOpener | null = null) {
  return renderWithProviders(sheet(opener));
}

/** The fold's own toggle: its summary, named by the words of the button it replaced. */
async function toggle(user: UserEvent) {
  await user.click(screen.getByText('media.makers.ask_director'));
}

beforeEach(() => {
  port.asked = [];
  port.data = undefined;
  port.loading = false;
  port.error = null;
  port.refetch.mockClear();
});

describe('WorkMakers', () => {
  it('reads nothing while folded, then the works at its first opening', async () => {
    port.data = { makers: [maker()] };
    const { user } = draw();

    expect(port.asked.every(asked => !asked)).toBe(true);
    expect(screen.queryByRole('heading', { name: 'Jane Doe' })).toBeNull();
    await toggle(user);

    expect(port.asked.at(-1)).toBe(true);
    expect(screen.getByRole('heading', { name: 'Jane Doe' })).toBeVisible();
  });

  it('folds again, and reopens on what was read, the others still drawn', async () => {
    const works = Array.from({ length: FIRST_WORKS_SHOWN + 3 }, (_, index) => work(100 + index));
    port.data = { makers: [maker({ works, total: works.length })] };
    const { user } = draw({ openWork: vi.fn() });
    await toggle(user);
    await user.click(screen.getByRole('button', { name: 'media.makers.more' }));

    await toggle(user);
    expect(screen.getByRole('heading', { name: 'Jane Doe' })).not.toBeVisible();
    await toggle(user);

    expect(screen.getByRole('heading', { name: 'Jane Doe' })).toBeVisible();
    expect(screen.getAllByRole('article')).toHaveLength(FIRST_WORKS_SHOWN + 3);
  });

  it('marks the work shown, opening nothing, and opens the others in their sheet', async () => {
    port.data = { makers: [maker()] };
    const openWork = vi.fn();
    const { user } = draw({ openWork });
    await toggle(user);

    expect(screen.queryByRole('button', { name: 'Work 10' })).toBeNull();
    expect(screen.getByText('media.makers.this_film')).toBeInTheDocument();
    expect(screen.getByText('media.makers.series')).toBeInTheDocument();
    expect(screen.getAllByText('2016 · Science-fiction').length).toBeGreaterThan(0);
    await user.click(screen.getByRole('button', { name: 'Work 12' }));
    expect(openWork).toHaveBeenCalledWith({
      ref: { kind: 'tv', tmdb_id: 12 },
      title: 'Work 12',
      posterUrl: '/api/v1/media/images/tmdb-w342-12.jpg',
    });
  });

  it('draws the latest first, the others on a press, the keyboard on the first they bring', async () => {
    const works = Array.from({ length: FIRST_WORKS_SHOWN + 3 }, (_, index) => work(100 + index));
    port.data = { makers: [maker({ works, total: works.length })] };
    const { user } = draw({ openWork: vi.fn() });
    await toggle(user);

    expect(screen.getAllByRole('article')).toHaveLength(FIRST_WORKS_SHOWN);
    await user.click(screen.getByRole('button', { name: 'media.makers.more' }));

    expect(screen.getAllByRole('article')).toHaveLength(FIRST_WORKS_SHOWN + 3);
    expect(document.activeElement).toBe(
      screen.getByRole('button', { name: `Work ${100 + FIRST_WORKS_SHOWN}` })
    );
  });

  it('hands the keyboard past the work shown here, else to the maker’s shelf', async () => {
    const works = Array.from({ length: FIRST_WORKS_SHOWN + 2 }, (_, index) =>
      work(100 + index, { current: index === FIRST_WORKS_SHOWN })
    );
    port.data = { makers: [maker({ works, total: works.length })] };
    const passed = draw({ openWork: vi.fn() });
    await toggle(passed.user);
    await passed.user.click(screen.getByRole('button', { name: 'media.makers.more' }));

    expect(document.activeElement).toBe(
      screen.getByRole('button', { name: `Work ${100 + FIRST_WORKS_SHOWN + 1}` })
    );
    passed.unmount();

    // No sheet to open them in: nothing the others bring opens, the shelf holds the keyboard.
    const closed = draw(null);
    await toggle(closed.user);
    await closed.user.click(screen.getByRole('button', { name: 'media.makers.more' }));

    expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Jane Doe' }));
  });

  it('starts folded and unread when another work takes the sheet, never showing the last one’s', async () => {
    port.data = { makers: [maker()] };
    const { user, rerender } = draw({ openWork: vi.fn() });
    await toggle(user);
    expect(screen.getByRole('heading', { name: 'Jane Doe' })).toBeVisible();

    rerender(sheet({ openWork: vi.fn() }, 11));
    expect(port.asked.at(-1)).toBe(false);
    expect(screen.queryByRole('heading', { name: 'Jane Doe' })).toBeNull();

    // Opened in turn: the answer on hand is the last work's until its own lands.
    port.loading = true;
    await toggle(user);
    expect(port.asked.at(-1)).toBe(true);
    expect(screen.queryByRole('heading', { name: 'Jane Doe' })).toBeNull();
  });

  it('says a maker TMDB could not read, one with no work, and a cut', async () => {
    port.data = {
      makers: [
        maker({ tmdb_id: 1, name: 'Unread', status: 'unavailable', works: [], total: null }),
        maker({ tmdb_id: 2, name: 'Workless', status: 'empty', works: [], total: 0 }),
        maker({ tmdb_id: 3, name: 'Prolific', total: 450, truncated: true }),
      ],
    };
    const { user } = draw();
    await toggle(user);

    expect(screen.getByText('media.makers.unavailable')).toBeInTheDocument();
    expect(screen.getByText('media.makers.empty')).toBeInTheDocument();
    expect(screen.getByText('media.makers.cut')).toBeInTheDocument();
  });

  it('says a work no maker of which TMDB names', async () => {
    port.data = { makers: [] };
    const { user } = draw();
    await toggle(user);

    expect(screen.getByText('media.makers.none')).toBeInTheDocument();
  });

  it('says a read that failed, and reads again on a press', async () => {
    port.error = new Error('down');
    const { user } = draw();
    await toggle(user);

    expect(screen.getByText('media.makers.failed')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /media\.cinema\.states\.retry/ }));
    expect(port.refetch).toHaveBeenCalled();
  });
});
