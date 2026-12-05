import { act, renderHook } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { NativeImagePlace } from '@/lib/writing/native-editor';
import type { WritingFigureReceipt } from '@/types/writing';

interface ReceiptRead {
  enabled?: boolean;
  onSuccess?: (data: WritingFigureReceipt) => void;
  onError?: (error: Error) => void;
}
const { mutate, query, fetchBlob, noted } = vi.hoisted(() => ({
  mutate: vi.fn(),
  query: {
    refetch: vi.fn(async () => {}),
    calls: [] as { endpoint: string; enabled: boolean | undefined }[],
    /** The receipt's read as the hook last asked for it: its answers arrive through it. */
    read: {} as ReceiptRead,
  },
  fetchBlob: vi.fn(),
  noted: vi.fn(),
}));
vi.mock('../useApiMutation', () => ({ useApiMutation: () => ({ mutate }) }));
vi.mock('../useApiQuery', () => ({
  useApiQuery: (endpoint: string, options: ReceiptRead) => {
    query.calls.push({ endpoint, enabled: options.enabled });
    query.read = options;
    return { refetch: query.refetch };
  },
}));
vi.mock('../useApplicationAccountLifetime', () => ({
  useApplicationAccountLifetime: () => ({ isCurrent: () => true }),
}));
vi.mock('@/lib/utils/attachment-blob', () => ({ fetchAttachmentBlob: fetchBlob }));
vi.mock('@/lib/writing/figure-activity', () => ({ noteFigureActivity: noted }));
import {
  FIGURE_GONE,
  FIGURE_INVALID,
  FIGURE_NO_DATA,
  FIGURE_RATE,
  FIGURE_UNKNOWN,
  FIGURE_UNREACHABLE,
  refusalCode,
  settledFigure,
  useWritingFigure,
  type PlaceFigure,
} from '../useWritingFigure';

const CARET: NativeImagePlace = {
  kind: 'inParagraph',
  target: { kind: 'block', nodeType: 'paragraph', nodeId: 'p1' },
  offset: 4,
};
const AFTER_TABLE: NativeImagePlace = {
  kind: 'after',
  target: { kind: 'block', nodeType: 'table', nodeId: 't1' },
};
const PICTURE = {
  attachment_id: 'file-1',
  mime_type: 'image/jpeg',
  alt: 'A lighthouse at dusk',
};

function receipt(overrides: Partial<WritingFigureReceipt> = {}): WritingFigureReceipt {
  return {
    id: 'job-1',
    kind: 'image',
    state: 'running',
    figure: null,
    error_code: null,
    ...overrides,
  };
}

/** An answer of the receipt's read lands, as the read door reports it to an enabled query. */
async function lands(answer: WritingFigureReceipt) {
  await act(async () => {
    if (query.read.enabled) query.read.onSuccess?.(answer);
  });
}

/** A read of the receipt fails with this HTTP status. */
async function fails(status: number) {
  await act(async () => {
    if (query.read.enabled) query.read.onError?.(Object.assign(new Error('read'), { status }));
  });
}

function mount(place = vi.fn<PlaceFigure>(async () => true)) {
  const hook = renderHook(() => useWritingFigure({ owner: 'owner', documentId: 'doc', place }));
  return { ...hook, place };
}

beforeEach(() => {
  mutate.mockReset();
  fetchBlob.mockReset();
  noted.mockReset();
  query.refetch.mockClear();
  query.read = {};
  query.calls.length = 0;
  fetchBlob.mockResolvedValue(new Blob(['image'], { type: 'image/jpeg' }));
});

it('asks, waits for the receipt, reads the picture back and hands it to the editor', async () => {
  mutate.mockResolvedValue(receipt());
  const { result, place } = mount();

  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'A lighthouse at dusk' }, CARET);
  });
  expect(mutate).toHaveBeenCalledExactlyOnceWith(
    '/writing/doc/figures',
    expect.objectContaining({ kind: 'image', description: 'A lighthouse at dusk' })
  );
  expect(mutate.mock.lastCall?.[1].command_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(result.current.state).toEqual({ phase: 'waiting', kind: 'image', job: 'job-1' });
  expect(result.current.busy).toBe(true);
  // The receipt is read at its own address, and only while a figure is awaited.
  expect(query.calls.at(-1)).toEqual({ endpoint: '/writing/doc/figures/job-1', enabled: true });

  // Still running: nothing settles, the wait goes on.
  await lands(receipt());
  expect(result.current.state.phase).toBe('waiting');
  await lands(receipt({ state: 'ready', figure: PICTURE }));

  expect(fetchBlob).toHaveBeenCalledExactlyOnceWith('file-1', expect.any(AbortSignal));
  // Where it was asked for, however the caret moved since.
  expect(place).toHaveBeenCalledExactlyOnceWith(expect.any(File), 'A lighthouse at dusk', CARET);
  const file = place.mock.calls[0][0];
  expect([file.name, file.type]).toEqual(['figure.jpg', 'image/jpeg']);
  expect(result.current.state).toEqual({ phase: 'placed', kind: 'image' });
  expect(result.current.busy).toBe(false);
  // The document's usage history is told twice: a request was admitted, then it settled.
  expect(noted).toHaveBeenCalledTimes(2);
  expect(noted).toHaveBeenCalledWith('doc');
});

it('keeps a picture the editor refused and inserts it later at the caret', async () => {
  mutate.mockResolvedValue(receipt({ kind: 'chart' }));
  const place = vi.fn<PlaceFigure>(async () => false);
  const { result } = mount(place);
  await act(async () => {
    await result.current.ask(
      { kind: 'chart', description: '', selection: { rows: [['a', '1']] } },
      AFTER_TABLE
    );
  });
  await lands(receipt({ kind: 'chart', state: 'ready', figure: PICTURE }));

  expect(result.current.state).toMatchObject({ phase: 'kept', kind: 'chart', alt: PICTURE.alt });
  expect(result.current.busy).toBe(false);

  place.mockResolvedValue(true);
  await act(async () => {
    await result.current.insertKept(CARET);
  });
  expect(place.mock.lastCall?.[2]).toEqual(CARET);
  // The picture already on hand is not read from the server again.
  expect(fetchBlob).toHaveBeenCalledOnce();
  expect(result.current.state).toEqual({ phase: 'placed', kind: 'chart' });
});

it('tells the code of a figure that produced no picture, and can be closed', async () => {
  mutate.mockResolvedValue(receipt({ kind: 'chart' }));
  const { result, place } = mount();
  await act(async () => {
    await result.current.ask({ kind: 'chart', description: '', selection: { text: '1 2' } }, CARET);
  });
  await lands(receipt({ kind: 'chart', state: 'failed', error_code: 'writing_chart_unfaithful' }));

  expect(result.current.state).toEqual({
    phase: 'failed',
    kind: 'chart',
    code: 'writing_chart_unfaithful',
  });
  expect(place).not.toHaveBeenCalled();
  act(() => result.current.dismiss());
  expect(result.current.state).toEqual({ phase: 'idle' });
});

it('settles at once a request the server answered as already finished', async () => {
  mutate.mockResolvedValue(receipt({ state: 'ready', figure: PICTURE }));
  const { result, place } = mount();

  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'x' }, CARET);
  });

  expect(place).toHaveBeenCalledOnce();
  expect(result.current.state).toEqual({ phase: 'placed', kind: 'image' });
});

it('ignores a second request while a figure is awaited, and a stale receipt', async () => {
  mutate.mockResolvedValue(receipt());
  const { result, place } = mount();
  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'first' }, CARET);
  });
  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'second' }, CARET);
  });
  expect(mutate).toHaveBeenCalledOnce();

  // Another job's receipt (an answer on its way when the request changed) settles nothing.
  await lands(receipt({ id: 'another-job', state: 'ready', figure: PICTURE }));
  expect(place).not.toHaveBeenCalled();
  expect(result.current.state.phase).toBe('waiting');
});

it('inserts the picture once when its finished receipt is read twice', async () => {
  mutate.mockResolvedValue(receipt());
  const { result, place } = mount();
  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'x' }, CARET);
  });
  const done = receipt({ state: 'ready', figure: PICTURE });

  // Two reads were on their way: both answers arrive before the hook renders again.
  await act(async () => {
    query.read.onSuccess?.(done);
    query.read.onSuccess?.(done);
  });

  expect(place).toHaveBeenCalledOnce();
  expect(fetchBlob).toHaveBeenCalledOnce();
});

it('reads a picture it cannot fetch back as a failure, never as an insertion', async () => {
  mutate.mockResolvedValue(receipt({ state: 'ready', figure: PICTURE }));
  fetchBlob.mockRejectedValue(new Error('attachment fetch failed: 404'));
  const { result, place } = mount();

  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'x' }, CARET);
  });

  expect(place).not.toHaveBeenCalled();
  expect(result.current.state).toEqual({
    phase: 'failed',
    kind: 'image',
    code: FIGURE_UNREACHABLE,
  });
});

it.each([
  [{ status: 409, data: { detail: { error_code: 'writing_assist_busy' } } }, 'writing_assist_busy'],
  [{ status: 429, data: { detail: { error: 'rate_limit_exceeded' } } }, FIGURE_RATE],
  [{ status: 422, data: { detail: [] } }, FIGURE_INVALID],
  [new Error('network'), FIGURE_UNREACHABLE],
])('names a refused request by its code (%#)', async (error, code) => {
  expect(refusalCode(error)).toBe(code);
  mutate.mockRejectedValue(error);
  const { result } = mount();

  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'x' }, CARET);
  });

  expect(result.current.state).toEqual({ phase: 'failed', kind: 'image', code });
});

it('asks again with the SAME command when its answer never came, so nothing is produced twice', async () => {
  mutate.mockRejectedValueOnce(new Error('network'));
  mutate.mockResolvedValue(receipt({ state: 'ready', figure: PICTURE }));
  const { result, place } = mount();
  const sent = () => mutate.mock.calls.map(call => call[1].command_id);

  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'A lighthouse' }, CARET);
  });
  expect(result.current.state).toMatchObject({ phase: 'failed', code: FIGURE_UNREACHABLE });
  // The same request again is the same command: the server answers with the receipt it has.
  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'A lighthouse' }, AFTER_TABLE);
  });
  expect(sent()[1]).toBe(sent()[0]);
  // Its picture goes where it is asked for NOW.
  expect(place.mock.lastCall?.[2]).toEqual(AFTER_TABLE);

  // Answered, the command is spent: the same words asked again are a new figure.
  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'A lighthouse' }, CARET);
  });
  expect(sent()[2]).not.toBe(sent()[0]);
});

it('mints a new command when what is asked changed since the lost answer', async () => {
  mutate.mockRejectedValueOnce(new Error('network'));
  mutate.mockResolvedValue(receipt());
  const { result } = mount();

  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'A lighthouse' }, CARET);
  });
  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'A harbour' }, CARET);
  });

  const [first, second] = mutate.mock.calls.map(call => call[1].command_id);
  expect(second).not.toBe(first);
});

it('ends the wait on a receipt that no longer exists, and keeps waiting through a failed read', async () => {
  mutate.mockResolvedValue(receipt());
  const { result, place } = mount();
  await act(async () => {
    await result.current.ask({ kind: 'image', description: 'x' }, CARET);
  });

  // A read that failed is a read to try again: nothing is claimed about the figure.
  await fails(503);
  expect(result.current.state.phase).toBe('waiting');

  await fails(404);
  expect(result.current.state).toEqual({ phase: 'failed', kind: 'image', code: FIGURE_UNKNOWN });
  expect(place).not.toHaveBeenCalled();
});

it('says a selection that held nothing to chart, without asking the server', () => {
  const { result } = mount();

  act(() => result.current.refuseEmpty());

  expect(result.current.state).toEqual({ phase: 'failed', kind: 'chart', code: FIGURE_NO_DATA });
  expect(mutate).not.toHaveBeenCalled();
});

it('reads a finished receipt: its picture, its code, or a picture no longer kept', () => {
  expect(settledFigure(receipt({ state: 'ready', figure: PICTURE }))).toEqual(PICTURE);
  expect(settledFigure(receipt({ state: 'ready', figure: null }))).toBe(FIGURE_GONE);
  expect(settledFigure(receipt({ state: 'failed', error_code: 'writing_image_failed' }))).toBe(
    'writing_image_failed'
  );
  expect(settledFigure(receipt({ state: 'cancelled' }))).toBe('writing_assist_failed');
});
