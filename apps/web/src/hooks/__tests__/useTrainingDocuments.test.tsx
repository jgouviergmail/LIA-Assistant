/** Native multipart requests, partial failures and editor lifetime remain observable. */
import { act, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { theatreWorkspace } from '../../../e2e/fixtures/training';
import { useTrainingDocuments } from '../useTrainingDocuments';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
const bounds = theatreWorkspace().bounds;

it('adds independent document previews without creating an ordinary attachment and removes one', async () => {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async (url, config) => {
    expect(String(url)).toContain('/training/theatre/documents/preview');
    expect(config?.body).toBeInstanceOf(FormData);
    const body = config?.body;
    if (!(body instanceof FormData)) throw new Error('Expected multipart');
    const file = body.get('file');
    if (!(file instanceof File)) throw new Error('Expected file');
    return Response.json({ name: file.name, text: `Read ${file.name}` });
  });
  vi.stubGlobal('fetch', fetcher);
  const hook = renderHook(() => useTrainingDocuments([], bounds));
  await act(async () =>
    hook.result.current.add([
      new File(['Terms'], 'contract.txt'),
      new File(['Facts'], 'report.txt'),
    ])
  );
  expect(hook.result.current.documents.map(document => document.name)).toEqual([
    'contract.txt',
    'report.txt',
  ]);
  expect(fetcher).toHaveBeenCalledTimes(2);
  act(() => hook.result.current.remove(0));
  expect(hook.result.current.documents[0].name).toBe('report.txt');
});

it('keeps an earlier successful preview when the next file fails, without automatic retry', async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ name: 'first.txt', text: 'Read facts.' }))
    .mockResolvedValueOnce(
      Response.json({ detail: { error_code: 'training_document_empty' } }, { status: 422 })
    );
  vi.stubGlobal('fetch', fetcher);
  const hook = renderHook(() => useTrainingDocuments([], bounds));
  await act(async () =>
    hook.result.current.add([new File(['Facts'], 'first.txt'), new File([''], 'scan.pdf')])
  );
  expect(hook.result.current.documents).toEqual([{ name: 'first.txt', text: 'Read facts.' }]);
  expect(hook.result.current.error).toBe('unreadable');
  expect(hook.result.current.busy).toBe(false);
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it('enforces count before upload and refuses an oversized combined preview without discarding earlier text', async () => {
  const existing = { name: 'existing.txt', text: 'x'.repeat(bounds.documents_chars) };
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValue(Response.json({ name: 'extra.txt', text: 'More text.' }));
  vi.stubGlobal('fetch', fetcher);
  const hook = renderHook(() => useTrainingDocuments([existing], bounds));
  await act(async () =>
    hook.result.current.add(
      Array.from({ length: bounds.documents_count }, () => new File([''], 'file.txt'))
    )
  );
  expect(fetcher).not.toHaveBeenCalled();
  expect(hook.result.current.error).toBe('too_many');
  await act(async () => hook.result.current.add([new File(['More'], 'extra.txt')]));
  expect(hook.result.current.error).toBe('total_too_long');
  expect(hook.result.current.documents).toEqual([existing]);
});

it('cancels the request when the editor leaves and never starts a second simultaneous import', async () => {
  const pending = Promise.withResolvers<Response>();
  let signal: AbortSignal | null | undefined;
  const fetcher = vi.fn<typeof fetch>().mockImplementation((_url, config) => {
    signal = config?.signal;
    return pending.promise;
  });
  vi.stubGlobal('fetch', fetcher);
  const hook = renderHook(() => useTrainingDocuments([], bounds));
  let operation: Promise<void> | undefined;
  act(() => {
    operation = hook.result.current.add([new File(['Facts'], 'brief.txt')]);
  });
  await act(async () => hook.result.current.add([new File(['Again'], 'other.txt')]));
  expect(fetcher).toHaveBeenCalledTimes(1);
  hook.unmount();
  expect(signal?.aborted).toBe(true);
  pending.resolve(Response.json({ name: 'brief.txt', text: 'Facts' }));
  await operation;
});
