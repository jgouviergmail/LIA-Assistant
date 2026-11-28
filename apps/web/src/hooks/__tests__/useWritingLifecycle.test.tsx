/**
 * A refused lifecycle act carries the cause it named, so a duplicate refused at the document
 * ceiling is said as a full library, never as « check the saved version ».
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { act, renderHook } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import type { WritingDocument, WritingSnapshot } from '@/types/writing';

const mutations = vi.hoisted(() => ({
  WritingArchive: vi.fn<(endpoint: string, body?: unknown) => Promise<unknown>>(),
  WritingDelete: vi.fn<(endpoint: string, body?: unknown) => Promise<unknown>>(),
  WritingDuplicate: vi.fn<(endpoint: string, body?: unknown) => Promise<unknown>>(),
}));
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: ({ componentName }: { componentName: keyof typeof mutations }) => ({
    mutate: mutations[componentName],
  }),
}));
vi.mock('@/hooks/useApplicationAccountLifetime', () => ({
  useApplicationAccountLifetime: () => ({ isCurrent: () => true }),
}));
vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
import { useWritingLifecycle } from '../useWritingLifecycle';

function writingDocument(id: string): WritingDocument {
  return {
    id,
    title: 'Notes',
    format: 'md',
    revision: 2,
    created_at: '2026-11-26T08:00:00Z',
    updated_at: '2026-11-26T08:00:00Z',
    archived: false,
    has_original: false,
  };
}

function refused(code: string, status: number): ApiError {
  return new ApiError(code, status, { detail: { error_code: code } });
}

beforeEach(() => {
  for (const mutate of Object.values(mutations)) mutate.mockReset();
});

describe('useWritingLifecycle', () => {
  it('reports a duplicate refused at the document ceiling with that cause', async () => {
    mutations.WritingDuplicate.mockRejectedValueOnce(refused('writing_document_quota', 429));
    const { result } = renderHook(() => useWritingLifecycle('en', 'owner'));

    const report = await act(() => result.current.run('duplicate', [writingDocument('a')]));

    expect(report).toEqual({
      completed: [],
      failed: ['a'],
      refusal: { key: 'writing.sourceRefusal.documentLimit', retryable: false },
    });
  });

  it('names no cause for a conflict, so the edit view keeps its own sentence', async () => {
    mutations.WritingArchive.mockRejectedValueOnce(refused('writing_revision_conflict', 409));
    const { result } = renderHook(() => useWritingLifecycle('en', 'owner'));

    const report = await act(() => result.current.run('archive', [writingDocument('a')]));

    expect(report).toEqual({ completed: [], failed: ['a'], refusal: null });
  });

  it('keeps the first cause a selection named, after a failure that named none', async () => {
    const copy: WritingSnapshot = {
      document: { ...writingDocument('copy'), revision: 1 },
      text: '',
    };
    mutations.WritingDuplicate.mockRejectedValueOnce(new Error('Connection lost'))
      .mockRejectedValueOnce(refused('writing_storage_quota', 429))
      .mockRejectedValueOnce(refused('writing_document_quota', 429))
      .mockResolvedValueOnce(copy);
    const { result } = renderHook(() => useWritingLifecycle('en', 'owner'));
    const selection = ['a', 'b', 'c', 'd'].map(writingDocument);

    const report = await act(() => result.current.run('duplicate', selection));

    expect(report?.failed).toEqual(['a', 'b', 'c']);
    expect(report?.completed).toEqual([{ id: 'd', copyId: 'copy' }]);
    expect(report?.refusal).toEqual({
      key: 'writing.sourceRefusal.storageLimit',
      retryable: false,
    });
  });
});
