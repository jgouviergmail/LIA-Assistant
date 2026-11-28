/**
 * The messages on screen, by what they weigh (lot 9): the mailbox's order until a line is chosen,
 * a sort that keeps it among equals, a « Priority » that never empties the screen, and rows that
 * forget the answer once they changed.
 */
import { act, render, renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { TriagedMessage } from '@/lib/workbench/assist';
import { mailLines, type MailLine } from '@/lib/workbench/mail';
import type { MailSummary } from '@/lib/workbench/types';
import type { MailAnalysisMarks, MailCategory } from '@/types/mail-analysis';

const { post, bounds, toast } = vi.hoisted(() => ({
  post: vi.fn(),
  bounds: { value: { textMax: 100, instructionMax: 10, dictates: false } as object | null },
  toast: Object.assign(vi.fn(), { info: vi.fn(), error: vi.fn() }),
}));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { post },
}));
vi.mock('../../WorkbenchShell', () => ({ useAssistBounds: () => bounds.value }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, unknown>) =>
      values?.count ? `${key} ${String(values.count)}` : key,
  }),
}));

import { analysedLines, triagedLines, useMailTriage } from '../useMailTriage';

function line(id: string): MailLine {
  const message: MailSummary = {
    id,
    thread_id: id,
    sender: null,
    subject: id,
    snippet: '',
    received_at: null,
    is_read: true,
    is_starred: false,
    has_attachments: false,
    label_ids: [],
  };
  return { key: id, message, members: [message] };
}

/** A mail received at `at` in conversation `thread`. */
function mail(id: string, thread: string, at: string): MailSummary {
  return { ...line(id).message, thread_id: thread, received_at: at };
}

/** A conversation's line, its mails in the listing's order. */
function thread(...members: MailSummary[]): MailLine {
  const [first] = members;
  return { key: `thread:${first.thread_id}`, message: first, members };
}

function weighed(id: string, importance: string, category = 'other'): TriagedMessage {
  return { id, importance, category };
}

const PAGE = [line('m1'), line('m2'), line('m3')];
const ids = (lines: readonly MailLine[]) => lines.map(item => item.message.id);

function Chip({ chip }: { chip: ReactNode }) {
  return <div>{chip}</div>;
}

async function pick(chip: ReactNode, label: string) {
  const user = userEvent.setup();
  render(<Chip chip={chip} />);
  await user.click(screen.getByRole('button', { name: /workbench\.assist\.triage\.label/ }));
  await user.click(await screen.findByRole('menuitemradio', { name: label }));
}

beforeEach(() => {
  vi.clearAllMocks();
  bounds.value = { textMax: 100, instructionMax: 10, dictates: false };
});

describe('triagedLines', () => {
  const known = new Map([
    ['m1', weighed('m1', 'low', 'newsletter')],
    ['m3', weighed('m3', 'high', 'work')],
  ]);

  it('puts what matters first, what it could not read among the ordinary', () => {
    expect(ids(triagedLines(PAGE, known, 'important'))).toEqual(['m3', 'm2', 'm1']);
  });

  it('groups by kind, the unknown last', () => {
    expect(ids(triagedLines(PAGE, known, 'category'))).toEqual(['m3', 'm1', 'm2']);
  });

  it('keeps only what is priority', () => {
    expect(ids(triagedLines(PAGE, known, 'priority'))).toEqual(['m3']);
  });

  it('keeps the mailbox’s order among equals', () => {
    expect(ids(triagedLines(PAGE, new Map(), 'important'))).toEqual(['m1', 'm2', 'm3']);
  });

  it('never moves an unknown kind ahead of a known one', () => {
    const odd = new Map([['m1', weighed('m1', 'normal', 'invented')]]);
    expect(ids(triagedLines([line('m1'), line('m3')], odd, 'category'))).toEqual(['m3', 'm1']);
  });
});

describe('useMailTriage', () => {
  it('asks nothing and changes nothing until a line is chosen', () => {
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25));

    expect(result.current.lines).toBe(PAGE);
    expect(result.current.on).toBe(false);
    expect(post).not.toHaveBeenCalled();
  });

  it('offers nothing where a click may not ask a model, nor on an empty page', () => {
    bounds.value = null;
    expect(renderHook(() => useMailTriage('en', PAGE, 25)).result.current.chip).toBeFalsy();

    bounds.value = { textMax: 100, instructionMax: 10, dictates: false };
    expect(renderHook(() => useMailTriage('en', [], 25)).result.current.chip).toBeFalsy();
  });

  it('weighs the page once, and sorts it', async () => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 0, usage: null });
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25));

    await pick(result.current.chip, 'workbench.assist.triage.important');

    await waitFor(() => expect(result.current.on).toBe(true));
    expect(ids(result.current.lines)).toEqual(['m3', 'm1', 'm2']);
    expect(post).toHaveBeenCalledExactlyOnceWith(
      '/tool-assists/mail/triage',
      { message_ids: ['m1', 'm2', 'm3'] },
      expect.anything()
    );
  });

  it('asks for one page at most', async () => {
    post.mockResolvedValue({ items: [weighed('m1', 'high')], skipped: 0, usage: null });
    const { result } = renderHook(() => useMailTriage('en', PAGE, 2));

    await pick(result.current.chip, 'workbench.assist.triage.important');

    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0]?.[1]).toEqual({ message_ids: ['m1', 'm2'] });
  });

  it('says what could not be read', async () => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 2, usage: null });
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25));

    await pick(result.current.chip, 'workbench.assist.triage.important');

    await waitFor(() =>
      expect(toast.info).toHaveBeenCalledWith('workbench.assist.triage.skipped 2')
    );
  });

  it('never empties the screen: no priority is said, and the page stays', async () => {
    post.mockResolvedValue({ items: [weighed('m1', 'normal')], skipped: 0, usage: null });
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25));

    await pick(result.current.chip, 'workbench.assist.triage.priority');

    await waitFor(() =>
      expect(toast.info).toHaveBeenCalledWith('workbench.assist.triage.none_priority')
    );
    expect(result.current.on).toBe(false);
    expect(result.current.lines).toBe(PAGE);
  });

  it('says a refusal and leaves the page as it stood', async () => {
    post.mockRejectedValue(new Error('down'));
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25));

    await pick(result.current.chip, 'workbench.assist.triage.important');

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('workbench.assist.failed'));
    expect(result.current.lines).toBe(PAGE);
  });

  it('forgets the answer once a mail it never weighed arrives above the page', async () => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 0, usage: null });
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      { initialProps: { lines: PAGE as readonly MailLine[] } }
    );
    await pick(result.current.chip, 'workbench.assist.triage.important');
    await waitFor(() => expect(result.current.on).toBe(true));

    const next = [line('m4'), ...PAGE];
    act(() => rerender({ lines: next }));

    expect(result.current.on).toBe(false);
    expect(result.current.lines).toBe(next);
  });

  it('keeps the sort when an act took a mail away and the page refilled at its end', async () => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 0, usage: null });
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      { initialProps: { lines: PAGE as readonly MailLine[] } }
    );
    await pick(result.current.chip, 'workbench.assist.triage.important');
    await waitFor(() => expect(result.current.on).toBe(true));

    // m1 archived: the re-read brings the next page's first mail after the others.
    act(() => rerender({ lines: [line('m2'), line('m3'), line('m4')] }));

    expect(result.current.on).toBe(true);
    // Never weighed, the refilled mail ranks as an ordinary one.
    expect(ids(result.current.lines)).toEqual(['m3', 'm2', 'm4']);
    expect(post).toHaveBeenCalledOnce();
  });

  it('keeps the sort when a refilled mail joins a conversation already on the page', async () => {
    post.mockResolvedValue({ items: [weighed('c1', 'high')], skipped: 0, usage: null });
    const a1 = mail('a1', 'a', '2026-11-20T10:00:00Z');
    const b1 = mail('b1', 'b', '2026-11-20T09:00:00Z');
    const c1 = mail('c1', 'c', '2026-11-20T08:00:00Z');
    const page = [thread(a1), thread(b1), thread(c1)];
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      { initialProps: { lines: page as readonly MailLine[] } }
    );
    await pick(result.current.chip, 'workbench.assist.triage.important');
    await waitFor(() => expect(result.current.on).toBe(true));

    // a1 archived: the next page's first mail is an older reply of conversation b.
    const b0 = mail('b0', 'b', '2026-11-20T07:00:00Z');
    act(() => rerender({ lines: [thread(b1, b0), thread(c1)] }));

    expect(result.current.on).toBe(true);
    expect(post).toHaveBeenCalledOnce();
  });

  it('starts over when a newer mail joins a conversation on the page', async () => {
    post.mockResolvedValue({ items: [weighed('c1', 'high')], skipped: 0, usage: null });
    const b1 = mail('b1', 'b', '2026-11-20T09:00:00Z');
    const c1 = mail('c1', 'c', '2026-11-20T08:00:00Z');
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      { initialProps: { lines: [thread(b1), thread(c1)] as readonly MailLine[] } }
    );
    await pick(result.current.chip, 'workbench.assist.triage.important');
    await waitFor(() => expect(result.current.on).toBe(true));

    // One of the page's mails left, and a reply newer than the page arrived in its place.
    const c2 = mail('c2', 'c', '2026-11-20T11:00:00Z');
    act(() => rerender({ lines: [thread(c2, c1)] }));

    expect(result.current.on).toBe(false);
  });

  it.each([
    ['more mails were loaded than left', [...PAGE, line('m4')]],
    ['another page is shown', [line('m7'), line('m8')]],
  ])('starts over when %s', async (_case, next) => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 0, usage: null });
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      { initialProps: { lines: PAGE as readonly MailLine[] } }
    );
    await pick(result.current.chip, 'workbench.assist.triage.important');
    await waitFor(() => expect(result.current.on).toBe(true));

    act(() => rerender({ lines: next }));

    expect(result.current.on).toBe(false);
    expect(result.current.lines).toBe(next);
  });

  it('keeps the sort through a re-read that only took rows away or reordered them', async () => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 0, usage: null });
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      { initialProps: { lines: PAGE as readonly MailLine[] } }
    );
    await pick(result.current.chip, 'workbench.assist.triage.important');
    await waitFor(() => expect(result.current.on).toBe(true));

    // A re-read answers new rows: m1 archived, the others in another order.
    act(() => rerender({ lines: [line('m2'), line('m3')] }));
    expect(result.current.on).toBe(true);
    expect(ids(result.current.lines)).toEqual(['m3', 'm2']);
    act(() => rerender({ lines: [line('m3'), line('m2')] }));
    expect(ids(result.current.lines)).toEqual(['m3', 'm2']);
    expect(post).toHaveBeenCalledOnce();
  });

  it('gives the mailbox’s order back once « Priority » holds nothing a re-read left', async () => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 0, usage: null });
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      { initialProps: { lines: PAGE as readonly MailLine[] } }
    );
    await pick(result.current.chip, 'workbench.assist.triage.priority');
    await waitFor(() => expect(ids(result.current.lines)).toEqual(['m3']));

    // The last pressing mail archived from the priority view: never a blank list.
    const left = [line('m1'), line('m2')];
    act(() => rerender({ lines: left }));

    expect(result.current.on).toBe(false);
    expect(result.current.lines).toBe(left);
  });

  it('keeps the sort when only the newest mail of a conversation left', async () => {
    post.mockResolvedValue({ items: [weighed('b', 'high')], skipped: 0, usage: null });
    const thread = (id: string, threadId: string): MailSummary => ({
      ...line(id).message,
      thread_id: threadId,
    });
    const { result, rerender } = renderHook(
      ({ lines }: { lines: readonly MailLine[] }) => useMailTriage('en', lines, 25),
      {
        initialProps: {
          lines: mailLines([thread('a2', 't1'), thread('a1', 't1'), thread('b', 't2')], true),
        },
      }
    );
    await pick(result.current.chip, 'workbench.assist.triage.important');
    await waitFor(() => expect(result.current.on).toBe(true));

    // a2 archived: the conversation now stands for a1, a message the answer already covered.
    act(() => rerender({ lines: mailLines([thread('a1', 't1'), thread('b', 't2')], true) }));

    expect(result.current.on).toBe(true);
    expect(ids(result.current.lines)).toEqual(['b', 'a1']);
    expect(post).toHaveBeenCalledOnce();
  });

  it('starts over in another listing, even one showing only rows the page held', async () => {
    const marksOf = vi.fn(
      async (): Promise<MailAnalysisMarks> => ({
        covers: true,
        items: [{ message_id: 'm2', category: 'urgent' }],
      })
    );
    type Props = {
      lines: readonly MailLine[];
      marks?: (messageIds: readonly string[]) => Promise<MailAnalysisMarks>;
      listing: string;
    };
    const { result, rerender } = renderHook(
      ({ lines, marks, listing }: Props) => useMailTriage('en', lines, 25, marks, listing),
      { initialProps: { lines: PAGE, marks: marksOf, listing: 'inbox' } as Props }
    );
    await pick(result.current.chip, 'workbench.assist.triage.category');
    await waitFor(() => expect(result.current.on).toBe(true));

    // The starred view: no analysis there, and a subset of the inbox's rows.
    const starred = [line('m2')];
    act(() => rerender({ lines: starred, marks: undefined, listing: 'starred' }));

    expect(result.current.on).toBe(false);
    expect(result.current.lines).toBe(starred);
    expect(result.current.noteOf(starred[0].message)).toBeUndefined();
  });

  it('says a row’s kind only when sorted by kind', async () => {
    post.mockResolvedValue({ items: [weighed('m1', 'normal', 'work')], skipped: 0, usage: null });
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25));
    expect(result.current.noteOf(PAGE[0].message)).toBeUndefined();

    await pick(result.current.chip, 'workbench.assist.triage.category');

    await waitFor(() => expect(result.current.on).toBe(true));
    expect(result.current.noteOf(PAGE[0].message)).toBe('workbench.assist.triage.categories.work');
    expect(result.current.noteOf(PAGE[1].message)).toBeUndefined();
  });
});

describe('where the inbox analysis covers the list (owner, 2026-11-25)', () => {
  const BOX = ['noise', 'unknown', 'billing', 'information', 'important', 'action', 'urgent'].map(
    line
  );
  const MARKS = new Map<string, MailCategory | null>([
    ['noise', 'noise'],
    ['billing', 'billing'],
    ['information', 'information'],
    ['important', 'important'],
    ['action', 'action'],
    ['urgent', 'urgent'],
  ]);
  const covered = (items: MailAnalysisMarks['items']): MailAnalysisMarks => ({
    covers: true,
    items,
  });

  it('sorts in the analysis’ own order, a mail not analysed yet never under noise', () => {
    expect(ids(analysedLines(BOX, MARKS, 'important'))).toEqual([
      'urgent',
      'action',
      'important',
      'information',
      'unknown',
      'billing',
      'noise',
    ]);
    expect(ids(analysedLines(BOX, MARKS, 'priority'))).toEqual(['action', 'urgent']);
  });

  it('reads the analysis and asks no model: one judgement of a mail, never two', async () => {
    const marksOf = vi.fn(async () =>
      covered([
        { message_id: 'm2', category: 'urgent' },
        { message_id: 'm3', category: 'noise' },
      ])
    );
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25, marksOf));

    await pick(result.current.chip, 'workbench.assist.triage.category');

    await waitFor(() => expect(result.current.on).toBe(true));
    expect(ids(result.current.lines)).toEqual(['m2', 'm1', 'm3']);
    expect(result.current.noteOf(PAGE[1].message)).toBe(
      'workbench.mail.analysis.categories.urgent'
    );
    expect(result.current.noteOf(PAGE[0].message)).toBeUndefined();
    expect(marksOf).toHaveBeenCalledExactlyOnceWith(['m1', 'm2', 'm3']);
    expect(post).not.toHaveBeenCalled();
  });

  it('weighs the page with its model where the analysis does not cover it', async () => {
    post.mockResolvedValue({ items: [weighed('m3', 'high')], skipped: 0, usage: null });
    const marksOf = vi.fn(async (): Promise<MailAnalysisMarks> => ({ covers: false, items: [] }));
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25, marksOf));

    await pick(result.current.chip, 'workbench.assist.triage.important');

    await waitFor(() => expect(result.current.on).toBe(true));
    expect(ids(result.current.lines)).toEqual(['m3', 'm1', 'm2']);
    expect(post).toHaveBeenCalledOnce();
  });

  it('says an analysis it could not read, and pays no second judgement', async () => {
    const marksOf = vi.fn(async (): Promise<MailAnalysisMarks> => {
      throw new Error('down');
    });
    const { result } = renderHook(() => useMailTriage('en', PAGE, 25, marksOf));

    await pick(result.current.chip, 'workbench.assist.triage.important');

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('workbench.assist.triage.analysis_unread')
    );
    expect(post).not.toHaveBeenCalled();
    expect(result.current.lines).toBe(PAGE);
  });
});
