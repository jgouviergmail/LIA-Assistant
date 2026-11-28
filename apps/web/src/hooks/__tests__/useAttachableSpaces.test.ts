/**
 * `useAttachableSpaces` — the spaces the « + » opens before their documents.
 *
 * Read only while the dialog shows them; a re-read keeps what is on screen;
 * a failure with nothing received reads as an error, never as « no space ».
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';

import { useAttachableSpaces } from '../useAttachableSpaces';
import type { RAGSpace, RAGSpaceListResponse } from '@/types/rag-spaces';

const mockApi = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock('@/lib/api-client', async () => {
  const actual = await vi.importActual<typeof import('@/lib/api-client')>('@/lib/api-client');
  return { ...actual, default: mockApi, apiClient: mockApi };
});

afterEach(() => vi.clearAllMocks());

function space(over: Partial<RAGSpace> = {}): RAGSpace {
  return {
    id: 'space-a',
    name: 'Health',
    description: null,
    is_active: true,
    is_favorite: false,
    kind: null,
    document_count: 3,
    ready_document_count: 2,
    total_size: 2048,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-02T00:00:00Z',
    ...over,
  };
}

const LISTING: RAGSpaceListResponse = { spaces: [space()], total: 1 };

describe('useAttachableSpaces', () => {
  it('asks nothing while the dialog does not show the spaces', async () => {
    mockApi.get.mockResolvedValue(LISTING);
    const { result, rerender } = renderHook(
      ({ enabled }: { enabled: boolean }) => useAttachableSpaces(enabled),
      { initialProps: { enabled: false } }
    );
    await Promise.resolve();
    expect(mockApi.get).not.toHaveBeenCalled();
    expect(result.current.loading).toBe(false);

    rerender({ enabled: true });
    await waitFor(() => expect(result.current.spaces).toHaveLength(1));
    expect(mockApi.get.mock.calls[0][0]).toBe('/rag-spaces');
    expect(result.current.spaces[0].ready_document_count).toBe(2);
  });

  it('is a first load from the moment it is enabled, before its request even leaves', async () => {
    // The request leaves a microtask later: in between, « no space yet » would flash in.
    const response = Promise.withResolvers<RAGSpaceListResponse>();
    mockApi.get.mockReturnValue(response.promise);
    const { result, rerender } = renderHook(
      ({ enabled }: { enabled: boolean }) => useAttachableSpaces(enabled),
      { initialProps: { enabled: false } }
    );
    expect(result.current.loading).toBe(false);

    rerender({ enabled: true });
    expect(result.current.loading).toBe(true);
    expect(result.current.spaces).toEqual([]);
    await act(async () => response.resolve(LISTING));
    expect(result.current.loading).toBe(false);
    expect(result.current.spaces).toEqual(LISTING.spaces);
  });

  it('reads a failure with nothing received as an error, never as no space', async () => {
    mockApi.get.mockRejectedValue(new Error('boom'));
    const { result } = renderHook(() => useAttachableSpaces(true));
    await waitFor(() => expect(result.current.error).toBe(true));
    expect(result.current.spaces).toEqual([]);
    expect(result.current.loading).toBe(false);
  });
});
