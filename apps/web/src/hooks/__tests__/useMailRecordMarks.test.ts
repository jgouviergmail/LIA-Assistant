/**
 * useMailRecordMarks — what was created from the rows of a mail listing (owner, 2026-12-02).
 *
 * Read apart from the listing, LIA's own record: the rows on screen are asked a page at a time,
 * each with its Message-ID; page one read again is asked again; a source kept for a mail on screen
 * asks its row again at once; a read that fails marks nothing.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { act, renderHook, waitFor } from '@/__tests__/test-utils';
import { noteSourceKept, type RecordSourceKind } from '@/lib/workbench/record-sources';
import type { MailSummary } from '@/lib/workbench/types';

const { post } = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { post },
}));

import { useMailRecordMarks } from '../useMailRecordMarks';

function row(id: string, overrides: Partial<MailSummary> = {}): MailSummary {
  return {
    id,
    thread_id: `t-${id}`,
    sender: null,
    subject: `Subject ${id}`,
    snippet: '',
    received_at: null,
    is_read: true,
    is_starred: false,
    has_attachments: false,
    label_ids: [],
    rfc_id: `<${id}@example.com>`,
    ...overrides,
  };
}

function marks(...items: [string, RecordSourceKind[]][]) {
  return { items: items.map(([id, kinds]) => ({ id, kinds })) };
}

/** What a call asked for. */
function asked(call: number): { id: string; rfc_id: string | null }[] {
  return (post.mock.calls[call]?.[1] as { messages: { id: string; rfc_id: string | null }[] })
    .messages;
}

interface Listing {
  enabled?: boolean;
  read: number;
  rows: MailSummary[];
  pageSize?: number;
}

function marksOf(initial: Listing) {
  return renderHook(
    ({ enabled = true, read, rows, pageSize = 25 }: Listing) =>
      useMailRecordMarks(enabled, read, rows, pageSize),
    { initialProps: initial }
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  post.mockResolvedValue(marks());
});

describe('useMailRecordMarks', () => {
  it('asks the page shown, each mail with its Message-ID, and gives each row its kinds', async () => {
    post.mockResolvedValue(marks(['m1', ['event', 'task']]));
    const shown = [row('m1'), row('m2', { rfc_id: null })];

    const { result } = marksOf({ read: 1, rows: shown });

    await waitFor(() => expect(result.current(shown[0])).toEqual(['event', 'task']));
    expect(post).toHaveBeenCalledTimes(1);
    expect(post.mock.calls[0][0]).toBe('/workbench/record-sources/mail-marks');
    expect(asked(0)).toEqual([
      { id: 'm1', rfc_id: '<m1@example.com>' },
      { id: 'm2', rfc_id: null },
    ]);
    expect(result.current(shown[1])).toBeUndefined();
  });

  it('asks a page at a time, and nothing while nothing is shown or it is off', async () => {
    const shown = [row('a'), row('b'), row('c')];
    marksOf({ read: 0, rows: [] });
    marksOf({ enabled: false, read: 1, rows: shown });
    expect(post).not.toHaveBeenCalled();

    marksOf({ read: 1, rows: shown, pageSize: 2 });

    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(asked(0).map(ref => ref.id)).toEqual(['a', 'b']);
    expect(asked(1).map(ref => ref.id)).toEqual(['c']);
  });

  it('marks nothing, and keeps the list, when the read fails', async () => {
    post.mockRejectedValue(new Error('not connected'));
    const shown = [row('m1')];

    const { result } = marksOf({ read: 1, rows: shown });

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(result.current(shown[0])).toBeUndefined();
  });

  it('asks a row again at once when a source is kept for its mail', async () => {
    const shown = [row('m1'), row('m2')];
    const { result } = marksOf({ read: 1, rows: shown });
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));

    post.mockResolvedValue(marks(['m2', ['reminder']]));
    act(() => noteSourceKept('m2'));

    await waitFor(() => expect(result.current(shown[1])).toEqual(['reminder']));
    expect(asked(1)).toEqual([{ id: 'm2', rfc_id: '<m2@example.com>' }]);
    // A mail no row shows asks nothing.
    act(() => noteSourceKept('elsewhere'));
    expect(post).toHaveBeenCalledTimes(2);
  });

  it('lets a mark go when its row, asked again, has none any more', async () => {
    post.mockResolvedValue(marks(['m1', ['reminder']]));
    const shown = [row('m1')];
    const { result, rerender } = marksOf({ read: 1, rows: shown });
    await waitFor(() => expect(result.current(shown[0])).toEqual(['reminder']));

    // The reminder rang and was deleted: page one read again answers no mark.
    post.mockResolvedValue(marks());
    rerender({ read: 2, rows: shown });

    await waitFor(() => expect(result.current(shown[0])).toBeUndefined());
  });
});
