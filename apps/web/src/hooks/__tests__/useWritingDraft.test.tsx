import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { WritingSave, WritingSnapshot } from '@/types/writing';

const { write, isCurrent } = vi.hoisted(() => ({ write: vi.fn(), isCurrent: () => true }));
vi.mock('@/hooks/useWriting', () => ({ WRITING_API: '/writing', useWritingSave: () => write }));
vi.mock('@/hooks/useApplicationAccountLifetime', () => ({
  useApplicationAccountLifetime: () => ({ isCurrent }),
}));
import { formatWordParagraph } from '@/lib/writing/word-paragraphs';
import { formatWordSelection } from '@/lib/writing/word-styles';
import { useWritingDraft } from '../useWritingDraft';
import { useWritingNativeDraft } from '../useWritingNativeDraft';
import { ApiError } from '@/lib/api-client';

const initial: WritingSnapshot = {
  document: {
    id: 'draft',
    title: 'Notes',
    format: 'md',
    revision: 1,
    created_at: '2026-11-23T10:00:00Z',
    updated_at: '2026-11-23T10:00:00Z',
    archived: false,
    has_original: false,
  },
  text: 'Start',
};

beforeEach(() => {
  vi.useFakeTimers();
  write.mockReset().mockImplementation(async (_url: string, command: WritingSave) => ({
    ...initial,
    document: { ...initial.document, revision: command.expected_revision + 1 },
    text: command.text,
  }));
});
afterEach(() => vi.useRealTimers());

describe('document editing checkpoints', () => {
  it('re-exports a corrected native document after a definite unsupported-package refusal', async () => {
    const word: WritingSnapshot = { ...initial, document: { ...initial.document, format: 'docx' } };
    write.mockRejectedValueOnce(new ApiError('Unsupported package', 415));
    const { result } = renderHook(() => {
      const native = useWritingNativeDraft(true);
      return { native, draft: useWritingDraft('owner', word, true, native) };
    });
    let body = 'refused export';
    act(() => {
      result.current.native.bind(async () => new Blob([body]));
      result.current.native.changed();
    });
    await act(() => result.current.draft.save());
    expect(result.current.draft.status).toBe('invalid');
    const refused: unknown = write.mock.calls[0][1];
    if (!(refused instanceof FormData)) throw new Error('Expected native bytes');
    body = 'corrected export';
    act(() => result.current.native.changed());
    write.mockResolvedValueOnce({ ...word, document: { ...word.document, revision: 2 } });
    await act(() => result.current.draft.save());
    const corrected: unknown = write.mock.calls[1][1];
    if (!(corrected instanceof FormData)) throw new Error('Expected a corrected native save');
    const file = corrected.get('file');
    if (!(file instanceof Blob)) throw new Error('Expected an exported package');
    expect(await file.text()).toBe('corrected export');
    expect(corrected.get('command')).not.toBe(refused.get('command'));
    expect(result.current.draft.dirty).toBe(false);
  });
  it('retries a native save with the same bytes and identity and keeps newer native typing dirty', async () => {
    const word: WritingSnapshot = {
      ...initial,
      document: { ...initial.document, format: 'docx' },
      word_blocks: [{ id: 0, text: 'Start', editable: true, heading: null }],
    };
    write.mockRejectedValueOnce(new Error('lost acknowledgement'));
    const { result } = renderHook(() => {
      const native = useWritingNativeDraft(true);
      const draft = useWritingDraft('owner', word, true, native);
      return { native, draft };
    });
    act(() => {
      result.current.native.bind(async () => new Blob(['first export']));
      result.current.native.changed();
    });
    await act(() => vi.advanceTimersByTimeAsync(5000));
    const firstPayload: unknown = write.mock.calls[0][1];
    expect(firstPayload).toBeInstanceOf(FormData);
    if (!(firstPayload instanceof FormData)) throw new Error('Expected a native save');
    const firstCommand = firstPayload.get('command');
    act(() => result.current.native.changed());
    write.mockResolvedValueOnce({
      ...word,
      text: 'First',
      document: { ...word.document, revision: 2 },
    });
    await act(() => result.current.draft.save());
    const retryPayload: unknown = write.mock.calls[1][1];
    if (!(retryPayload instanceof FormData)) throw new Error('Expected a native retry');
    expect(retryPayload.get('command')).toBe(firstCommand);
    const originalFile = firstPayload.get('file'),
      retryFile = retryPayload.get('file');
    expect(originalFile).toBeInstanceOf(Blob);
    expect(retryFile).toBeInstanceOf(Blob);
    if (!(originalFile instanceof Blob) || !(retryFile instanceof Blob))
      throw new Error('Expected exact native blobs');
    expect(await retryFile.text()).toBe(await originalFile.text());
    expect(write.mock.calls[1][0]).toBe('/writing/draft/native');
    expect(result.current.native.dirty).toBe(true);
    expect(result.current.draft.base.document.revision).toBe(2);
  });
  it('does not resave when the API expands omitted Word style properties to null', async () => {
    const block = { id: 0, text: 'Words', editable: true, heading: null };
    const word: WritingSnapshot = {
      ...initial,
      document: { ...initial.document, format: 'docx' },
      word_blocks: [block],
    };
    write.mockResolvedValue({
      ...word,
      document: { ...word.document, revision: 2 },
      word_blocks: [
        {
          ...block,
          styles: [{ start: 0, end: 5, formatting: { bold: true, italic: null, underline: null } }],
          paragraph_formatting: {
            alignment: 'center',
            heading: null,
            list_kind: null,
            line_spacing: null,
          },
        },
      ],
    });
    const { result } = renderHook(() => useWritingDraft('owner', word, true));
    act(() => {
      const bold = formatWordSelection(block, 0, 5, { bold: true });
      result.current.setBlocks([
        formatWordParagraph(bold, { start: 0, end: 0 }, { alignment: 'center' }),
      ]);
    });
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(result.current.dirty).toBe(false);
    await act(() => vi.advanceTimersByTimeAsync(30000));
    expect(write).toHaveBeenCalledTimes(1);
  });
  it('waits for five quiet seconds after the last native change, though no change renders', async () => {
    const word: WritingSnapshot = { ...initial, document: { ...initial.document, format: 'docx' } };
    write.mockResolvedValue({ ...word, document: { ...word.document, revision: 2 } });
    let renders = 0;
    const { result } = renderHook(() => {
      renders++;
      const native = useWritingNativeDraft(true);
      return { native, draft: useWritingDraft('owner', word, true, native) };
    });
    act(() => {
      result.current.native.bind(async () => new Blob(['typed']));
    });
    const bound = renders;
    for (let index = 0; index < 3; index++) {
      act(() => result.current.native.changed());
      await act(() => vi.advanceTimersByTimeAsync(1500));
    }
    // Typing renders once, as the draft becomes unsaved, and never again per keystroke.
    expect(renders).toBe(bound + 1);
    // The last change came at 3 s: nothing is saved before 8 s.
    await act(() => vi.advanceTimersByTimeAsync(3400));
    expect(write).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(write).toHaveBeenCalledTimes(1);
    expect(result.current.draft.dirty).toBe(false);
  });

  it('checkpoints continuous native typing within thirty seconds', async () => {
    const word: WritingSnapshot = { ...initial, document: { ...initial.document, format: 'docx' } };
    write.mockResolvedValue({ ...word, document: { ...word.document, revision: 2 } });
    const { result } = renderHook(() => {
      const native = useWritingNativeDraft(true);
      return { native, draft: useWritingDraft('owner', word, true, native) };
    });
    act(() => {
      result.current.native.bind(async () => new Blob(['typed']));
    });
    for (let index = 0; index < 29; index++) {
      act(() => result.current.native.changed());
      await act(() => vi.advanceTimersByTimeAsync(1000));
    }
    expect(write).not.toHaveBeenCalled();
    act(() => result.current.native.changed());
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(write).toHaveBeenCalledTimes(1);
  });

  it('groups typing with short pauses into one durable revision after five idle seconds', async () => {
    const { result } = renderHook(() => useWritingDraft('owner', initial, true));
    for (const text of ['Start a', 'Start a sen', 'Start a sentence.']) {
      act(() => result.current.setText(text));
      await act(() => vi.advanceTimersByTimeAsync(1500));
    }
    expect(write).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(3500));
    expect(write).toHaveBeenCalledTimes(1);
    expect(result.current.base.text).toBe('Start a sentence.');
    expect(result.current.dirty).toBe(false);
  });

  it('bounds unsaved continuous typing to thirty seconds without capturing a stale draft', async () => {
    const { result } = renderHook(() => useWritingDraft('owner', initial, true));
    for (let index = 0; index < 30; index++) {
      act(() => result.current.setText(`Sentence ${index}`));
      await act(() => vi.advanceTimersByTimeAsync(1000));
    }
    expect(write).toHaveBeenCalledTimes(1);
    expect(result.current.base.text).toBe('Sentence 29');
  });

  it('does not save unchanged content and cancels a pending checkpoint after undo', async () => {
    const { result } = renderHook(() => useWritingDraft('owner', initial, true));
    await act(() => result.current.save());
    act(() => result.current.setText('Temporary'));
    await act(() => vi.advanceTimersByTimeAsync(500));
    act(() => result.current.setText(initial.text));
    await act(() => vi.advanceTimersByTimeAsync(30000));
    expect(write).not.toHaveBeenCalled();
  });

  it('keeps edits typed while saving and checkpoints them after the first acknowledgement', async () => {
    const response = Promise.withResolvers<WritingSnapshot>();
    write.mockReturnValueOnce(response.promise);
    const { result } = renderHook(() => useWritingDraft('owner', initial, true));
    act(() => result.current.setText('First'));
    await act(() => vi.advanceTimersByTimeAsync(5000));
    act(() => result.current.setText('First and second'));
    await act(async () =>
      response.resolve({
        ...initial,
        text: 'First',
        document: { ...initial.document, revision: 2 },
      })
    );
    expect(result.current.text).toBe('First and second');
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(result.current.base.text).toBe('First and second');
    expect(result.current.base.document.revision).toBe(3);
  });
});
