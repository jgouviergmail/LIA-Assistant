/**
 * A copy of something the person holds, opened in Rédaction (owner request 2026-12-03): one
 * command per file while its answer is unknown — a retry replays it, the server opens the same
 * draft —, a second press refused while one is under way, the file being opened alone said busy,
 * a refusal said in the person's words, and the draft opened.
 */
import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/lib/api-client';
import type { WritingSnapshot } from '@/types/writing';

const mutate = vi.hoisted(() => vi.fn());
const push = vi.hoisted(() => vi.fn());
const toast = vi.hoisted(() => ({ error: vi.fn() }));
const config = vi.hoisted(() => ({
  value: { features: { writing_enabled: true, writing_docx_enabled: false } },
}));
vi.mock('sonner', () => ({ toast }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: () => ({ mutate, loading: false, error: null }),
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({ config: config.value, loading: false, error: null }),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner' } }) }));
vi.mock('@/hooks/useApplicationAccountLifetime', () => ({
  useApplicationAccountLifetime: () => ({ isCurrent: () => true }),
}));
vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

import { sourceKey, useOpenInWriting } from '../useOpenInWriting';

const PATH = '/writing/from-knowledge-document';
const NOTES = { space_id: 's1', document_id: 'd1' };
const draft: WritingSnapshot = {
  document: {
    id: '0a023551-fa03-4cd8-ba25-53bed38500a8',
    title: 'Notes',
    format: 'md',
    revision: 1,
    created_at: '2026-12-03T08:00:00Z',
    updated_at: '2026-12-03T08:00:00Z',
    archived: false,
    has_original: true,
  },
  text: '',
};

beforeEach(() => {
  vi.clearAllMocks();
  config.value = { features: { writing_enabled: true, writing_docx_enabled: false } };
});

describe('useOpenInWriting', () => {
  it('opens a copy through its source’s door, then the draft it became', async () => {
    mutate.mockResolvedValueOnce(draft);
    const { result } = renderHook(() => useOpenInWriting('en', PATH));
    await act(() => result.current.open(NOTES));
    expect(mutate).toHaveBeenCalledExactlyOnceWith(PATH, {
      ...NOTES,
      command_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
    });
    expect(push).toHaveBeenCalledExactlyOnceWith(`/en/dashboard/writing/${draft.document.id}`);
    expect(result.current.pending).toBeNull();
  });

  it('replays the same command after a lost answer, and starts a new one for another file', async () => {
    mutate.mockRejectedValueOnce(new Error('Connection lost'));
    const { result } = renderHook(() => useOpenInWriting('en', PATH));
    await act(() => result.current.open(NOTES));
    expect(toast.error).toHaveBeenCalledExactlyOnceWith('writing.sourceRefusal.importFailed');
    expect(push).not.toHaveBeenCalled();

    mutate.mockResolvedValueOnce(draft);
    await act(() => result.current.open({ document_id: 'd1', space_id: 's1' }));
    expect(mutate.mock.calls[1]).toEqual(mutate.mock.calls[0]);

    mutate.mockResolvedValueOnce(draft);
    await act(() => result.current.open({ space_id: 's1', document_id: 'd2' }));
    expect(mutate.mock.calls[2]?.[1].command_id).not.toBe(mutate.mock.calls[0]?.[1].command_id);
  });

  it('says the file being opened alone, and refuses a second press meanwhile', async () => {
    const answer = Promise.withResolvers<WritingSnapshot>();
    mutate.mockReturnValueOnce(answer.promise);
    const { result } = renderHook(() => useOpenInWriting('en', PATH));
    let first: Promise<void> = Promise.resolve();
    act(() => {
      first = result.current.open(NOTES);
    });
    expect(result.current.pending).toBe(sourceKey(NOTES));
    expect(result.current.pending).not.toBe(sourceKey({ space_id: 's1', document_id: 'd2' }));
    await act(() => result.current.open({ space_id: 's1', document_id: 'd2' }));
    expect(mutate).toHaveBeenCalledOnce();

    await act(async () => {
      answer.resolve(draft);
      await first;
    });
    expect(result.current.pending).toBeNull();
  });

  it('says a library at its ceiling as such', async () => {
    mutate.mockRejectedValueOnce(
      new ApiError('writing_document_quota', 429, {
        detail: { error_code: 'writing_document_quota' },
      })
    );
    const { result } = renderHook(() => useOpenInWriting('en', PATH));
    await act(() => result.current.open(NOTES));
    expect(toast.error).toHaveBeenCalledExactlyOnceWith('writing.sourceRefusal.documentLimit');
  });

  it('opens what Rédaction opens on this instance, and nothing where it is off', () => {
    const { result, rerender } = renderHook(() => useOpenInWriting('en', PATH));
    expect(result.current.canOpen('notes.md')).toBe(true);
    expect(result.current.canOpen('plan.docx')).toBe(false);
    config.value = { features: { writing_enabled: false, writing_docx_enabled: false } };
    rerender();
    expect(result.current.canOpen('notes.md')).toBe(false);
  });

  it('knows one file by its fields, whatever their order', () => {
    expect(sourceKey({ a: '1', b: '2' })).toBe(sourceKey({ b: '2', a: '1' }));
    expect(sourceKey({ a: '1' })).not.toBe(sourceKey({ a: '2' }));
  });
});
