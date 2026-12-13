/**
 * `useApiQuery` reads an answer through its schema when it is given one.
 *
 * The answer is decoded where it arrives, once, outside any render: what the
 * schema accepts is the data, what it refuses is a failed read like any other
 * (stated, retryable, the answer on screen kept) and is reported to the server,
 * which otherwise holds a successful request and nothing else.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';

import { z } from '@/lib/zod';
import { AnswerRefused } from '@/lib/server-answer';
import { useApiQuery } from '../useApiQuery';

const { mockApi, trackAnswerRefusal } = vi.hoisted(() => ({
  mockApi: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  trackAnswerRefusal: vi.fn(),
}));

vi.mock('@/lib/api-client', async () => {
  const actual = await vi.importActual<typeof import('@/lib/api-client')>('@/lib/api-client');
  return { ...actual, default: mockApi, apiClient: mockApi };
});
vi.mock('@/lib/product-telemetry', () => ({ trackAnswerRefusal }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

const catalogue = z.object({
  sources: z.array(z.enum(['mail', 'sms'])),
  total: z.number().int().nonnegative().default(0),
});
type Catalogue = z.infer<typeof catalogue>;

afterEach(() => vi.clearAllMocks());

describe('useApiQuery — an answer read through its schema', () => {
  it('hands over the answer as the schema shaped it', async () => {
    const onSuccess = vi.fn();
    mockApi.get.mockResolvedValueOnce({ sources: ['mail'] });

    const { result } = renderHook(() =>
      useApiQuery<Catalogue>('/catalogue', { componentName: 'T', decode: catalogue, onSuccess })
    );

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toEqual({ sources: ['mail'], total: 0 });
    expect(result.current.error).toBeNull();
    expect(onSuccess).toHaveBeenCalledExactlyOnceWith({ sources: ['mail'], total: 0 });
    expect(trackAnswerRefusal).not.toHaveBeenCalled();
  });

  it('states a refused answer as a failed read, shows nothing of it and reports it', async () => {
    const onSuccess = vi.fn();
    const onError = vi.fn();
    mockApi.get.mockResolvedValueOnce({ sources: ['mail', 'focus'] });

    const { result } = renderHook(() =>
      useApiQuery<Catalogue>('/catalogue', {
        componentName: 'T',
        decode: catalogue,
        onSuccess,
        onError,
      })
    );

    await waitFor(() => expect(result.current.error).not.toBeNull());
    expect(result.current.error).toBeInstanceOf(AnswerRefused);
    expect(result.current.data).toBeUndefined();
    expect(result.current.loading).toBe(false);
    expect(onSuccess).not.toHaveBeenCalled();
    expect(onError).toHaveBeenCalledOnce();
    expect(trackAnswerRefusal).toHaveBeenCalledExactlyOnceWith(
      'GET',
      '/catalogue',
      'invalid_value'
    );
  });

  it('keeps the answer on screen when a re-read is refused, and recovers on the next one', async () => {
    mockApi.get
      .mockResolvedValueOnce({ sources: ['mail'], total: 1 })
      .mockResolvedValueOnce({ sources: ['focus'] })
      .mockResolvedValueOnce({ sources: ['sms'], total: 2 });

    const { result } = renderHook(() =>
      useApiQuery<Catalogue>('/catalogue', { componentName: 'T', decode: catalogue })
    );
    await waitFor(() => expect(result.current.data).toEqual({ sources: ['mail'], total: 1 }));

    await act(async () => {
      await result.current.refetch();
    });
    expect(result.current.error).toBeInstanceOf(AnswerRefused);
    expect(result.current.data).toEqual({ sources: ['mail'], total: 1 });

    await act(async () => {
      await result.current.refetch();
    });
    expect(result.current.error).toBeNull();
    expect(result.current.data).toEqual({ sources: ['sms'], total: 2 });
  });

  it('names the method of a read made by POST', async () => {
    mockApi.post.mockResolvedValueOnce({ sources: ['focus'] });

    const { result } = renderHook(() =>
      useApiQuery<Catalogue>('/catalogue/search', {
        componentName: 'T',
        decode: catalogue,
        read: { method: 'POST', body: { q: 'x' } },
      })
    );

    await waitFor(() => expect(result.current.error).not.toBeNull());
    expect(trackAnswerRefusal).toHaveBeenCalledExactlyOnceWith(
      'POST',
      '/catalogue/search',
      'invalid_value'
    );
  });

  it('does not read again because the schema is a new object on each render', async () => {
    mockApi.get.mockResolvedValue({ sources: ['mail'] });

    const { result, rerender } = renderHook(() =>
      useApiQuery<Catalogue>('/catalogue', {
        componentName: 'T',
        decode: z.object({
          sources: z.array(z.enum(['mail', 'sms'])),
          total: z.number().int().nonnegative().default(0),
        }),
      })
    );
    await waitFor(() => expect(result.current.data).toBeDefined());
    rerender();
    rerender();

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(mockApi.get).toHaveBeenCalledOnce();
  });

  it('leaves an answer untouched when no schema is given', async () => {
    mockApi.get.mockResolvedValueOnce({ anything: ['goes'] });

    const { result } = renderHook(() => useApiQuery<unknown>('/raw', { componentName: 'T' }));

    await waitFor(() => expect(result.current.data).toEqual({ anything: ['goes'] }));
    expect(trackAnswerRefusal).not.toHaveBeenCalled();
  });
});
