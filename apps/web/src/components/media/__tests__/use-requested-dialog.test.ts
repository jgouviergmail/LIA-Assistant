/**
 * A panel's dialog (Media): the item the panel opened itself, or the request another part of the
 * page made — an address, a pick of tonight's card — until that request is closed. A newer
 * request makes whatever was open give way, in this panel and in the others: closing it never
 * uncovers an older dialog, and no dialog is left open behind another tab.
 */
import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { MediaOpenRequest } from '../open-request';
import { useRequestedDialog } from '../use-requested-dialog';

type Film = { tmdb_id: number };

const FILM_1: MediaOpenRequest = { id: 1, kind: 'film', film: { tmdb_id: 11 } };
const FILM_2: MediaOpenRequest = { id: 2, kind: 'film', film: { tmdb_id: 22 } };
const WORK_3: MediaOpenRequest = {
  id: 3,
  kind: 'work',
  ref: { kind: 'tv', tmdb_id: 33 },
  country: null,
};

function useFilmDialog(request: MediaOpenRequest | null) {
  return useRequestedDialog<'film', Film>(request, 'film', asked => asked.film);
}

describe('useRequestedDialog', () => {
  it('shows what the panel opened, and nothing once it is closed', () => {
    const { result } = renderHook(() => useFilmDialog(null));

    act(() => result.current.open({ tmdb_id: 5 }));
    expect(result.current.target).toEqual({ tmdb_id: 5 });
    act(() => result.current.close());
    expect(result.current.target).toBeNull();
  });

  it('shows a request of its kind until that request is closed, and never again', () => {
    const { result, rerender } = renderHook(({ request }) => useFilmDialog(request), {
      initialProps: { request: FILM_1 as MediaOpenRequest | null },
    });

    expect(result.current.target).toEqual({ tmdb_id: 11 });
    expect(result.current.asked).toBe(FILM_1);
    act(() => result.current.close());
    rerender({ request: FILM_1 });
    expect(result.current.target).toBeNull();
  });

  it('leaves a request of another kind to its own panel', () => {
    const { result } = renderHook(() => useFilmDialog(WORK_3));

    expect(result.current.target).toBeNull();
    expect(result.current.asked).toBeNull();
  });

  it('lets a newer request replace what the panel opened: closing it uncovers nothing', () => {
    const { result, rerender } = renderHook(({ request }) => useFilmDialog(request), {
      initialProps: { request: null as MediaOpenRequest | null },
    });
    act(() => result.current.open({ tmdb_id: 5 }));

    rerender({ request: FILM_2 });
    expect(result.current.target).toEqual({ tmdb_id: 22 });
    act(() => result.current.close());
    expect(result.current.target).toBeNull();
  });

  it('closes what the panel opened when another panel is asked for a dialog', () => {
    const { result, rerender } = renderHook(({ request }) => useFilmDialog(request), {
      initialProps: { request: FILM_1 as MediaOpenRequest | null },
    });
    act(() => result.current.close());
    act(() => result.current.open({ tmdb_id: 5 }));

    rerender({ request: WORK_3 });
    expect(result.current.target).toBeNull();
  });
});
