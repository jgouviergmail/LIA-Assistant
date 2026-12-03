/**
 * MessageList — a conversation's line is named by its conversation, never by its newest
 * message: a reply that arrives while the list is re-read (a mail came in) keeps the row
 * mounted, the keyboard on it and its tick (owner rule 2026-11-26: a refresh is transparent).
 */
import { describe, expect, it, vi } from 'vitest';

import { act, renderWithProviders, screen } from '@/__tests__/test-utils';
import type { WorkbenchPageState } from '@/hooks/useWorkbenchPage';
import { mailLines, selectedMembers } from '@/lib/workbench/mail';
import type { RecordSourceKind } from '@/lib/workbench/record-sources';
import type { MailSummary } from '@/lib/workbench/types';

import { MessageList, type MessageListProps } from '../MessageList';

function summary(id: string, thread: string, subject: string): MailSummary {
  return {
    id,
    thread_id: thread,
    sender: { name: 'Claire Martin', address: 'claire@example.org' },
    subject,
    snippet: '',
    received_at: '2026-11-26T09:00:00Z',
    is_read: true,
    is_starred: false,
    has_attachments: false,
    label_ids: [],
  };
}

function page(items: MailSummary[]): WorkbenchPageState<MailSummary> {
  return {
    items,
    nextToken: null,
    loading: false,
    refreshing: false,
    loadingMore: false,
    skipped: 0,
    truncated: false,
    error: null,
    read: 1,
    loadMore: vi.fn().mockResolvedValue(undefined),
    refresh: vi.fn().mockResolvedValue(undefined),
    replaceItem: vi.fn(),
    keepItem: vi.fn(),
  };
}

function propsOf(rows: MailSummary[], selected: ReadonlySet<string>): MessageListProps {
  return {
    lng: 'en',
    messages: page(rows),
    lines: mailLines(rows, true),
    openId: null,
    selected,
    selectable: true,
    density: 'comfortable',
    searching: false,
    whenOf: () => null,
    labelName: () => undefined,
    hrefOf: message => `/en/dashboard/tools/mail?id=${message.id}`,
    onOpen: vi.fn(),
    onToggle: vi.fn(),
    onRead: vi.fn(),
    moves: {
      archive: true,
      spam: true,
      notSpam: false,
      restore: false,
      forever: false,
      move: true,
    },
    onStar: vi.fn(),
    onSend: vi.fn(),
    onMove: vi.fn(),
    onForever: vi.fn(),
    draggable: false,
    onClearSearch: vi.fn(),
    linkRef: vi.fn(),
  };
}

describe('MessageList — a reply arriving in a conversation', () => {
  it('keeps the conversation’s row, its focus and its tick', () => {
    const before = [summary('m2', 't1', 'Dinner'), summary('m1', 't1', 'Dinner')];
    const ticked = new Set([mailLines(before, true)[0].key]);
    const view = renderWithProviders(<MessageList {...propsOf(before, ticked)} />);
    const tick = screen.getByRole('checkbox');
    act(() => tick.focus());
    expect(tick).toBeChecked();

    const after = [summary('m3', 't1', 'Dinner'), ...before];
    view.rerender(<MessageList {...propsOf(after, ticked)} />);

    expect(screen.getByRole('checkbox')).toBe(tick);
    expect(tick).toHaveFocus();
    expect(tick).toBeChecked();
    // The tick stands for the whole conversation, the reply included.
    expect(selectedMembers(mailLines(after, true), ticked).map(member => member.id)).toEqual([
      'm3',
      'm2',
      'm1',
    ]);
  });
});

describe('MessageList — what was created from a conversation', () => {
  it('marks its row with what any of its messages gave, each kind once, in one order', () => {
    // Owner, 2026-12-02: one icon per kind, whatever the number made.
    const rows = [summary('m2', 't1', 'Dinner'), summary('m1', 't1', 'Dinner')];
    const made: Record<string, RecordSourceKind[]> = {
      m2: ['task', 'reminder'],
      m1: ['event', 'task'],
    };
    renderWithProviders(
      <MessageList {...propsOf(rows, new Set())} madeOf={message => made[message.id]} />
    );

    const marks = screen
      .getAllByRole('img')
      .map(mark => mark.getAttribute('aria-label'))
      .filter(name => name?.startsWith('workbench.mail.made_'));
    expect(marks).toEqual([
      'workbench.mail.made_event',
      'workbench.mail.made_task',
      'workbench.mail.made_reminder',
    ]);
  });

  it('draws no mark where nothing was made', () => {
    renderWithProviders(
      <MessageList
        {...propsOf([summary('m1', 't1', 'Dinner')], new Set())}
        madeOf={() => undefined}
      />
    );

    expect(screen.queryByRole('img', { name: /workbench\.mail\.made_/ })).not.toBeInTheDocument();
  });
});
