/**
 * MessageRow — the owner's adjustments of 2026-11-27: what a row says of itself (its files, its
 * star) stands before the sender, the list tells a message's time before its day, and a row whose
 * acts fold (beside the reader, on a phone) keeps its delete beside the « ⋮ » — one control, never
 * a copy in the menu.
 */
import userEvent from '@testing-library/user-event';
import { act } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ROW_WIDTH, SLIDE_START, slideFinger } from '@/__tests__/finger-slide';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { MailMoves } from '@/lib/workbench/mail';
import type { MailSummary } from '@/lib/workbench/types';

import { MessagePhoneRow, MessageRow, type MessageRowProps } from '../MessageRow';

const MESSAGE: MailSummary = {
  id: 'm1',
  thread_id: 'm1',
  sender: { name: 'Claire Martin', address: 'claire@example.org' },
  subject: 'Budget meeting',
  snippet: 'Can we meet on Thursday?',
  received_at: '2026-11-25T09:00:00Z',
  is_read: true,
  is_starred: true,
  has_attachments: true,
  label_ids: [],
};

const INBOX: MailMoves = {
  archive: true,
  spam: true,
  notSpam: false,
  restore: false,
  forever: false,
  move: true,
};

function propsOf(change: Partial<MessageRowProps> = {}): MessageRowProps {
  return {
    lng: 'en',
    message: MESSAGE,
    when: { time: '10:00', day: 'Wed' },
    open: false,
    selected: false,
    selectable: false,
    density: 'comfortable',
    narrow: true,
    labelName: () => undefined,
    href: '/en/dashboard/tools/mail?id=m1',
    onOpen: vi.fn(),
    onToggle: vi.fn(),
    onRead: vi.fn(),
    moves: INBOX,
    onStar: vi.fn(),
    onSend: vi.fn(),
    onMove: vi.fn(),
    onForever: vi.fn(),
    linkRef: vi.fn(),
    ...change,
  };
}

function row(change: Partial<MessageRowProps> = {}) {
  return renderWithProviders(
    <ul>
      <MessageRow {...propsOf(change)} />
    </ul>
  );
}

/** Whether `earlier` comes before `later` in the document. */
function precedes(earlier: Element, later: Element): boolean {
  return Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING);
}

describe('MessageRow — what it says of itself', () => {
  it('puts its files and its star before the sender, in the sender’s first line', () => {
    row();
    const link = screen.getByRole('link', { name: /Budget meeting/ });
    const files = within(link).getByRole('img', { name: 'workbench.mail.has_attachments' });
    const star = within(link).getByRole('img', { name: 'workbench.mail.starred' });
    const sender = within(link).getByText('Claire Martin');

    expect(precedes(files, sender)).toBe(true);
    expect(precedes(star, sender)).toBe(true);
    // One first line holds the marks, then who and when; where the marks leave the sender too
    // little room they wrap before it, which a browser measures (`workbench-mail.spec.ts`).
    expect(files.parentElement?.parentElement?.contains(sender)).toBe(true);
  });

  it('keeps them at the end of a single line', () => {
    row({ density: 'compact', narrow: false });
    const link = screen.getByRole('link', { name: /Budget meeting/ });

    expect(within(link).queryByRole('img', { name: 'workbench.mail.has_attachments' })).toBeNull();
    expect(screen.getByRole('img', { name: 'workbench.mail.has_attachments' })).toBeInTheDocument();
  });

  it('draws a compact row in full beside the open message, where one line cannot hold it', () => {
    // About 320 px at `xl`: a 160-px sender column left the subject no room (2026-11-29).
    row({ density: 'compact', narrow: true });
    const link = screen.getByRole('link', { name: /Budget meeting/ });
    const files = within(link).getByRole('img', { name: 'workbench.mail.has_attachments' });

    expect(precedes(files, within(link).getByText('Claire Martin'))).toBe(true);
  });

  it('draws no empty place before the sender when it carries nothing', () => {
    row({ message: { ...MESSAGE, is_starred: false, has_attachments: false } });
    const sender = screen.getByText('Claire Martin');

    expect(sender.closest('span.flex')?.firstElementChild).toBe(sender.parentElement);
  });

  it('says what was created from it before the sender, each kind once, named', () => {
    // Owner, 2026-12-02: an event, a task, a reminder made from the mail, one icon each.
    row({ made: ['event', 'task', 'reminder'] });
    const link = screen.getByRole('link', { name: /Budget meeting/ });
    const event = within(link).getByRole('img', { name: 'workbench.mail.made_event' });
    const task = within(link).getByRole('img', { name: 'workbench.mail.made_task' });
    const reminder = within(link).getByRole('img', { name: 'workbench.mail.made_reminder' });
    const files = within(link).getByRole('img', { name: 'workbench.mail.has_attachments' });

    expect(precedes(event, task) && precedes(task, reminder)).toBe(true);
    expect(precedes(reminder, files)).toBe(true);
    expect(precedes(reminder, within(link).getByText('Claire Martin'))).toBe(true);
    // Its name is the mouse's title too.
    expect(event).toHaveAttribute('title', 'workbench.mail.made_event');
  });

  it('holds its marks place for what was made alone, at the end of a single line', () => {
    row({
      message: { ...MESSAGE, is_starred: false, has_attachments: false },
      made: ['task'],
      density: 'compact',
      narrow: false,
    });

    expect(screen.getByRole('img', { name: 'workbench.mail.made_task' })).toBeVisible();
  });
});

describe('MessageRow — when it arrived', () => {
  it('tells the time before the day, both heard', () => {
    row();
    const when = screen.getByText('10:00', { exact: false });

    expect(when.tagName).toBe('TIME');
    expect(when).toHaveAttribute('dateTime', MESSAGE.received_at);
    expect(when.textContent).toBe('10:00 Wed');
  });

  it('tells today by its time alone', () => {
    row({ when: { time: '10:00', day: null } });

    expect(screen.getByText('10:00').textContent).toBe('10:00');
  });
});

describe('MessageRow — its acts, folded', () => {
  it('keeps the delete beside the « ⋮ », once, and lists the others in its menu', async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    row({ onSend });

    const deletes = screen.getAllByRole('button', {
      name: 'workbench.mail.row_trash',
      hidden: true,
    });
    expect(deletes).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: 'workbench.mail.row_actions' }));
    expect(await screen.findByRole('menuitem', { name: 'workbench.mail.archive' })).toBeVisible();
    expect(screen.queryByRole('menuitem', { name: 'workbench.mail.trash' })).toBeNull();
    await user.keyboard('{Escape}');

    await user.click(deletes[0]);
    expect(onSend).toHaveBeenCalledWith(MESSAGE, 'trash');
  });

  it('keeps « delete forever » beside it where nothing goes to the trash', () => {
    row({ moves: { ...INBOX, archive: false, spam: false, restore: true, forever: true } });

    expect(
      screen.getByRole('button', { name: 'workbench.mail.row_delete_forever' })
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'workbench.mail.row_trash' })).toBeNull();
  });

  it('leaves the first line the room of the two squares at its end', () => {
    row();
    const line = screen.getByText('Claire Martin').closest('span[style]');

    expect(line).toHaveStyle({ '--row-acts': '2' });
  });

  it('draws a phone’s row as the row beside the reader: marks first, delete beside the « ⋮ »', async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    // Not narrowed by a reader: the width decides, and below `sm` the acts fold (CSS; the
    // geometry is proven in `e2e/smoke/workbench-mail.spec.ts`).
    row({ narrow: false, onSend });
    const link = screen.getByRole('link', { name: /Budget meeting/ });

    expect(
      precedes(
        within(link).getByRole('img', { name: 'workbench.mail.has_attachments' }),
        within(link).getByText('Claire Martin')
      )
    ).toBe(true);
    expect(screen.getByText('Claire Martin').closest('span[style]')).toHaveStyle({
      '--row-acts': '2',
    });
    const deletes = screen.getAllByRole('button', {
      name: 'workbench.mail.row_trash',
      hidden: true,
    });
    expect(deletes).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: 'workbench.mail.row_actions' }));
    expect(screen.queryByRole('menuitem', { name: 'workbench.mail.trash' })).toBeNull();
    await user.keyboard('{Escape}');
    await user.click(deletes[0]);
    expect(onSend).toHaveBeenCalledWith(MESSAGE, 'trash');
  });
});

function phoneRow(change: Partial<MessageRowProps> = {}) {
  renderWithProviders(
    <ul>
      <MessagePhoneRow {...propsOf({ narrow: false, ...change })} />
    </ul>
  );
  const surface = screen
    .getByRole('link', { name: /Budget meeting/ })
    .closest<HTMLElement>('[data-swipe-surface]');
  if (!surface) throw new Error('the phone row does not slide');
  return surface;
}

describe('MessagePhoneRow — every act in its « ⋮ », a slide either way deletes (owner, 2026-12-05)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function measured() {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
      DOMRect.fromRect({ width: ROW_WIDTH, height: 96 })
    );
  }

  it('folds the delete into the « ⋮ » with every other act', async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    phoneRow({ onSend });

    // No square of its own beside the « ⋮ »: the only one is the wide screens' row of icons
    // (`hidden sm:flex`), which a phone never draws (its geometry: `workbench-mail.spec.ts`).
    const squares = screen.queryAllByRole('button', {
      name: 'workbench.mail.row_trash',
      hidden: true,
    });
    expect(squares.every(square => square.closest('.hidden') !== null)).toBe(true);
    await user.click(screen.getByRole('button', { name: 'workbench.mail.row_actions' }));
    await user.click(await screen.findByRole('menuitem', { name: 'workbench.mail.trash' }));
    expect(onSend).toHaveBeenCalledWith(MESSAGE, 'trash');
  });

  it.each([
    ['left', SLIDE_START.x - 120],
    ['right', SLIDE_START.x + 120],
  ])('puts the mail in the trash when slid %s', async (_way, x) => {
    measured();
    const onSend = vi.fn(() => Promise.resolve());
    const onOpen = vi.fn();
    const surface = phoneRow({ onSend, onOpen });

    slideFinger(surface, x);

    await act(async () => undefined);
    expect(onSend).toHaveBeenCalledWith(MESSAGE, 'trash');
    // The slide opened nothing.
    expect(onOpen).not.toHaveBeenCalled();
  });

  it('deletes for good where the folder restores, its question asked by the act', async () => {
    measured();
    const onForever = vi.fn(() => Promise.resolve());
    const onSend = vi.fn();
    const surface = phoneRow({
      onForever,
      onSend,
      moves: { ...INBOX, archive: false, spam: false, restore: true, forever: true },
    });

    slideFinger(surface, SLIDE_START.x - 120);

    await act(async () => undefined);
    expect(onForever).toHaveBeenCalledWith(MESSAGE);
    expect(onSend).not.toHaveBeenCalled();
  });

  it('does not slide where no delete is offered', async () => {
    measured();
    const onForever = vi.fn();
    const onSend = vi.fn();
    const surface = phoneRow({
      onForever,
      onSend,
      moves: { ...INBOX, archive: false, spam: false, restore: true, forever: false },
    });

    slideFinger(surface, SLIDE_START.x - 120);

    await act(async () => undefined);
    expect(onForever).not.toHaveBeenCalled();
    expect(onSend).not.toHaveBeenCalled();
    expect(surface.style.transform).toBe('');
  });
});
