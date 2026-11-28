import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { get, post, patch, remove } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  remove: vi.fn(),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get, post, patch, delete: remove } };
});
import { ApiError } from '@/lib/api-client';
import type { NotebookEntry, NotebookPage } from '@/types/language';
import { useNotebook, useNotebookDoors } from '../useLanguageNotebook';

function entry(id: string, revision = 3): NotebookEntry {
  return {
    id,
    language: 'it',
    kind: 'word',
    term: 'il binario',
    gloss: 'the platform',
    example: '',
    note: '',
    origin: 'manual',
    source_attempt_id: null,
    status: 'learning',
    due_at: '2026-11-19T08:00:00Z',
    last_review_at: null,
    reps: 1,
    lapses: 0,
    revision,
    created_at: '2026-11-18T08:00:00Z',
  };
}

const PAGE: NotebookPage = {
  items: [entry('e1')],
  total: 1,
  offset: 0,
  limit: 30,
  bounds: {
    term_chars: 200,
    gloss_chars: 300,
    example_chars: 400,
    note_chars: 600,
    entries_max: 3000,
    page_size: 30,
  },
};

beforeEach(() => {
  vi.resetAllMocks();
  get.mockResolvedValue(PAGE);
});

describe('a page of the notebook', () => {
  it('asks for one language, filtered as the person asked, from where the page starts', async () => {
    const { result } = renderHook(() =>
      useNotebook('it', { kind: 'word', status: null, query: '  binario ' }, 30)
    );

    await waitFor(() => expect(result.current.data).toEqual(PAGE));
    expect(get).toHaveBeenCalledWith(
      '/language/notebook',
      expect.objectContaining({
        params: { language: 'it', kind: 'word', status: undefined, q: 'binario', offset: 30 },
      })
    );
  });
});

describe('the notebook doors', () => {
  it('change an entry at the revision it was read', async () => {
    patch.mockResolvedValueOnce(entry('e1', 4));
    const reread = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useNotebookDoors(reread));

    await act(async () => {
      await result.current.edit(entry('e1'), {
        kind: 'word',
        term: 'il binario',
        gloss: 'the track',
        example: '',
        note: '',
      });
    });

    expect(patch).toHaveBeenCalledWith(
      '/language/notebook/e1',
      expect.objectContaining({ gloss: 'the track', revision: 3 }),
      expect.anything()
    );
    expect(reread).toHaveBeenCalled();
  });

  it('mark, remove and remove many at their revisions', async () => {
    post.mockResolvedValue({});
    remove.mockResolvedValue(undefined);
    const { result } = renderHook(() => useNotebookDoors(vi.fn().mockResolvedValue(undefined)));

    await act(async () => {
      await result.current.known(entry('e1'), true);
      await result.current.known(entry('e5', 4), false);
      await result.current.remove(entry('e2', 7));
      await result.current.removeMany([entry('e3', 1), entry('e4', 9)]);
    });

    expect(post).toHaveBeenCalledWith(
      '/language/notebook/e1/known',
      { revision: 3, known: true },
      expect.anything()
    );
    // Set aside, then brought back into the reviews: the door says which.
    expect(post).toHaveBeenCalledWith(
      '/language/notebook/e5/known',
      { revision: 4, known: false },
      expect.anything()
    );
    expect(remove).toHaveBeenCalledWith(
      '/language/notebook/e2',
      expect.objectContaining({ body: JSON.stringify({ revision: 7 }) })
    );
    expect(post).toHaveBeenCalledWith(
      '/language/notebook/bulk-delete',
      {
        items: [
          { id: 'e3', revision: 1 },
          { id: 'e4', revision: 9 },
        ],
      },
      expect.anything()
    );
  });

  it('keep a refusal to say until the next act, whichever door it came from', async () => {
    post.mockRejectedValueOnce(
      new ApiError('full', 409, { detail: { error_code: 'language_notebook_full' } })
    );
    patch.mockResolvedValueOnce(entry('e1', 4));
    const { result } = renderHook(() => useNotebookDoors(vi.fn().mockResolvedValue(undefined)));

    let added = true;
    await act(async () => {
      added = (
        await result.current.add({
          language: 'it',
          kind: 'word',
          term: 'il treno',
          gloss: 'the train',
          example: '',
          note: '',
        })
      ).ok;
    });
    expect(added).toBe(false);
    expect(result.current.refusal).toBeInstanceOf(ApiError);

    await act(async () => {
      await result.current.edit(entry('e1'), {
        kind: 'word',
        term: 'il binario',
        gloss: 'the track',
        example: '',
        note: '',
      });
    });
    expect(result.current.refusal).toBeNull();
  });
});
