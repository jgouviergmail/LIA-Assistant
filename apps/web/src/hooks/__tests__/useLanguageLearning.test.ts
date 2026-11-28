import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { get, put, remove } = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), remove: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get, put, delete: remove } };
});
import { ApiError } from '@/lib/api-client';
import type { LanguageLearner, LearnerProfileRequest } from '@/types/language';
import { useLanguageLearners } from '../useLanguageLearning';

const ITALIAN: LanguageLearner = {
  language: 'it',
  level: 'B1',
  explanation_language: 'fr',
  variant: 'it-IT',
  goals: '',
  revision: 2,
  created_at: '2026-11-19T10:00:00Z',
  practised_at: null,
};
const REQUEST: LearnerProfileRequest = {
  level: 'B2',
  explanation_language: 'fr',
  variant: 'it-IT',
  goals: '',
  revision: 2,
};

function conflict(): ApiError {
  return new ApiError('conflict', 409, {
    detail: { error_code: 'language_learner_revision_conflict' },
  });
}

beforeEach(() => {
  vi.resetAllMocks();
  get.mockResolvedValue({ learners: [ITALIAN], goals_chars: 600 });
});

describe('the learner profiles', () => {
  it('says a refused save instead of throwing it, and reads the profiles again', async () => {
    const { result } = renderHook(() => useLanguageLearners());
    await waitFor(() => expect(result.current.learners.data?.learners).toEqual([ITALIAN]));
    put.mockRejectedValueOnce(conflict());
    get.mockResolvedValueOnce({ learners: [{ ...ITALIAN, revision: 3 }], goals_chars: 600 });

    let saved: LanguageLearner | null = ITALIAN;
    await act(async () => {
      saved = await result.current.save('it', REQUEST);
    });

    expect(saved).toBeNull();
    expect(result.current.refusal).toBeInstanceOf(ApiError);
    await waitFor(() => expect(result.current.learners.data?.learners[0].revision).toBe(3));
  });

  it('forgets the last refusal once a save goes through', async () => {
    const { result } = renderHook(() => useLanguageLearners());
    await waitFor(() => expect(result.current.learners.data).toBeDefined());
    put.mockRejectedValueOnce(conflict());
    await act(async () => {
      await result.current.save('it', REQUEST);
    });
    put.mockResolvedValueOnce({ ...ITALIAN, level: 'B2', revision: 3 });

    let saved: LanguageLearner | null = null;
    await act(async () => {
      saved = await result.current.save('it', { ...REQUEST, revision: 3 });
    });

    expect(saved).toEqual(expect.objectContaining({ level: 'B2' }));
    expect(result.current.refusal).toBeNull();
  });

  it('forgets a refused removal once a save goes through', async () => {
    const { result } = renderHook(() => useLanguageLearners());
    await waitFor(() => expect(result.current.learners.data).toBeDefined());
    remove.mockRejectedValueOnce(conflict());
    await act(async () => {
      await result.current.remove(ITALIAN);
    });
    put.mockResolvedValueOnce({ ...ITALIAN, level: 'B2', revision: 3 });

    await act(async () => {
      await result.current.save('it', REQUEST);
    });

    expect(result.current.refusal).toBeNull();
  });

  it('answers whether a removal went through, and says a refused one', async () => {
    const { result } = renderHook(() => useLanguageLearners());
    await waitFor(() => expect(result.current.learners.data).toBeDefined());
    remove.mockRejectedValueOnce(conflict());

    let removed = true;
    await act(async () => {
      removed = await result.current.remove(ITALIAN);
    });
    expect(removed).toBe(false);
    expect(result.current.refusal).toBeInstanceOf(ApiError);

    remove.mockResolvedValueOnce(undefined);
    await act(async () => {
      removed = await result.current.remove(ITALIAN);
    });
    expect(removed).toBe(true);
    expect(result.current.refusal).toBeNull();
  });
});
