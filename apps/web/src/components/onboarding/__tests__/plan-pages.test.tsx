/**
 * The guide's sentences, as the plan of the tour reads them.
 */
import { renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { Language } from '@/i18n/settings';
import { guidePageLabelKey } from '@/lib/user-guide/references';

import { readablePages, usePlanPages } from '../steps/plan-pages';

const world = vi.hoisted(() => ({ load: vi.fn(), warn: vi.fn() }));

vi.mock('@/lib/user-guide/page-sentences', () => ({ loadPageSentences: world.load }));
vi.mock('@/lib/logger', () => ({
  logger: { warn: world.warn, error: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

const echo = (key: string) => `«${key}»`;

beforeEach(() => {
  world.load.mockReset();
  world.warn.mockReset();
});

describe('readablePages', () => {
  it('keeps a plain sentence as it is', () => {
    expect(readablePages({ chat: 'The discussion with LIA.' }, 'en', echo)).toEqual({
      chat: 'The discussion with LIA.',
    });
  });

  it('sets a French sentence for the page: a sign stays with its word, an apostrophe is one', () => {
    const { home } = readablePages(
      { home: "Ta journée en un coup d'œil : météo, agenda." },
      'fr',
      echo
    );

    // A narrow card must not break the line just before the colon.
    expect(home).toBe('Ta journée en un coup d’œil\u00a0: météo, agenda.');
  });

  it('reads a reference as the label the application gives today', () => {
    const pages = readablePages({ faq: 'The user guide, and [[page:chat]].' }, 'en', echo);

    expect(pages.faq).toBe(`The user guide, and «${guidePageLabelKey('chat')}».`);
  });

  it('leaves out a sentence whose reference names nothing, and keeps the others', () => {
    const pages = readablePages(
      { home: 'Your day.', news: 'See [[page:gone]].', settings: 'Your preferences.' },
      'en',
      echo
    );

    expect(pages).toEqual({ home: 'Your day.', settings: 'Your preferences.' });
    expect(world.warn).toHaveBeenCalledExactlyOnceWith(
      'tour_page_sentence_unreadable',
      expect.objectContaining({ page: 'news' })
    );
  });
});

describe('usePlanPages', () => {
  it('answers nothing until the sentences are there, then gives them', async () => {
    world.load.mockResolvedValue({ chat: 'The discussion with LIA.' });

    const { result } = renderHook(() => usePlanPages('fr'));
    expect(result.current).toBeNull();

    await waitFor(() => expect(result.current).toEqual({ chat: 'The discussion with LIA.' }));
    expect(world.load).toHaveBeenCalledExactlyOnceWith('fr');
  });

  it('stays without sentences when their file does not come, and says so in the logs', async () => {
    world.load.mockRejectedValue(new Error('chunk not found'));

    const { result } = renderHook(() => usePlanPages('fr'));

    await waitFor(() =>
      expect(world.warn).toHaveBeenCalledWith(
        'tour_page_sentences_unavailable',
        expect.objectContaining({ language: 'fr' })
      )
    );
    expect(result.current).toBeNull();
  });

  it('never shows the sentences of another language while the new ones come', async () => {
    let german: (pages: Record<string, string>) => void = () => {};
    world.load.mockImplementation((lng: Language) =>
      lng === 'fr'
        ? Promise.resolve({ chat: 'La discussion avec LIA.' })
        : new Promise(resolve => (german = resolve))
    );
    const { result, rerender } = renderHook(({ lng }: { lng: Language }) => usePlanPages(lng), {
      initialProps: { lng: 'fr' },
    });
    await waitFor(() => expect(result.current).not.toBeNull());

    rerender({ lng: 'de' });

    expect(result.current).toBeNull();
    german({ chat: 'Das Gespräch mit LIA.' });
    await waitFor(() => expect(result.current).toEqual({ chat: 'Das Gespräch mit LIA.' }));
  });
});
