import { act, renderHook } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { WritingDraft } from '../useWritingDraft';
import type { WritingSnapshot } from '@/types/writing';

const { mutate } = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock('../useApiMutation', () => ({ useApiMutation: () => ({ mutate }) }));
vi.mock('../useApplicationAccountLifetime', () => ({
  useApplicationAccountLifetime: () => ({ isCurrent: () => true }),
}));
import { useWritingInsertion } from '../useWritingInsertion';

const snapshot: WritingSnapshot = {
  document: {
    id: 'word',
    title: 'Draft',
    format: 'docx',
    revision: 1,
    created_at: '2026-11-23T10:00:00Z',
    updated_at: '2026-11-23T10:00:00Z',
    archived: false,
    has_original: true,
  },
  text: 'Before',
  word_blocks: [{ id: 0, text: 'Before', editable: true, heading: null }],
};
function draft(overrides: Partial<WritingDraft> = {}): WritingDraft {
  return {
    base: snapshot,
    text: snapshot.text,
    blocks: snapshot.word_blocks ?? [],
    phrases: [],
    title: 'Draft',
    dirty: false,
    status: 'saved',
    save: async () => snapshot,
    adopt: vi.fn(),
    setText: vi.fn(),
    setBlocks: vi.fn(),
    setPhrases: vi.fn(),
    setTitle: vi.fn(),
    ...overrides,
  };
}
const selection = { blockId: 0, start: 3, end: 3, sectionStart: 0, sectionEnd: 6 };
beforeEach(() => mutate.mockReset());

it('saves pending text before insertion and uses its acknowledged revision', async () => {
  const save = vi.fn(async () => ({
    ...snapshot,
    document: { ...snapshot.document, revision: 2 },
  }));
  const onApply = vi.fn();
  mutate.mockResolvedValue({ ...snapshot, document: { ...snapshot.document, revision: 3 } });
  const { result } = renderHook(() =>
    useWritingInsertion({
      owner: 'owner',
      draft: draft({ dirty: true, save }),
      selection,
      canEdit: true,
      onApply,
      onBusy: vi.fn(),
    })
  );
  await act(async () => {
    result.current.table(2, 3);
  });
  expect(save).toHaveBeenCalledOnce();
  expect(mutate.mock.lastCall?.[1]).toMatchObject({
    expected_revision: 2,
    kind: 'table',
    rows: 2,
    columns: 3,
    block_id: 0,
    offset: 3,
  });
  expect(onApply).toHaveBeenCalledOnce();
  expect(result.current.takeFocus()).toBe(1);
  expect(result.current.takeFocus()).toBeNull();
});

it('replays the same image and command after a lost acknowledgement', async () => {
  mutate.mockRejectedValueOnce(new TypeError('Network lost')).mockResolvedValueOnce(snapshot);
  const { result } = renderHook(() =>
    useWritingInsertion({
      owner: 'owner',
      draft: draft(),
      selection,
      canEdit: true,
      onApply: vi.fn(),
      onBusy: vi.fn(),
    })
  );
  const file = new File(['raster'], 'clipboard.png', { type: 'image/png' });
  await act(async () => {
    result.current.image(file, selection);
  });
  const first: FormData = mutate.mock.calls[0][1];
  expect(first.get('file')).toBe(file);
  expect(result.current.failed).toBe(true);
  await act(async () => {
    result.current.retry();
  });
  const second: FormData = mutate.mock.calls[1][1];
  expect(second.get('command_id')).toBe(first.get('command_id'));
  expect(second.get('expected_revision')).toBe('1');
  expect(second.get('file')).toBe(file);
  expect(result.current.failed).toBe(false);
});

it('keeps a failed insertion said while its retry travels, until a retry is answered', async () => {
  const refused = Promise.withResolvers<WritingSnapshot>();
  mutate
    .mockRejectedValueOnce(new TypeError('Network lost'))
    .mockReturnValueOnce(refused.promise)
    .mockResolvedValueOnce(snapshot);
  const { result } = renderHook(() =>
    useWritingInsertion({
      owner: 'owner',
      draft: draft(),
      selection,
      canEdit: true,
      onApply: vi.fn(),
      onBusy: vi.fn(),
    })
  );
  await act(async () => {
    result.current.table(2, 2);
  });
  expect(result.current.failed).toBe(true);

  // On its way again: the failure stays said, so its Retry stays and says it is busy.
  act(() => result.current.retry());
  expect(result.current).toMatchObject({ failed: true, retryable: true, busy: true });

  // Refused again: still said, and tried again it lands.
  await act(async () => refused.reject(new TypeError('Network lost')));
  expect(result.current).toMatchObject({ failed: true, retryable: true, busy: false });
  await act(async () => {
    result.current.retry();
  });
  expect(result.current).toMatchObject({ failed: false, busy: false });
  expect(mutate).toHaveBeenCalledTimes(3);
});

it('does not publish an insertion when saving its source fails', async () => {
  const { result } = renderHook(() =>
    useWritingInsertion({
      owner: 'owner',
      draft: draft({ dirty: true, save: async () => undefined }),
      selection,
      canEdit: true,
      onApply: vi.fn(),
      onBusy: vi.fn(),
    })
  );
  await act(async () => {
    result.current.table(2, 2);
  });
  expect(mutate).not.toHaveBeenCalled();
  expect(result.current.busy).toBe(false);
});
