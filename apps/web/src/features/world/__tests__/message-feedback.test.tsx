/**
 * MessageFeedback — the Retry of an offline conversation stays on screen, busy, while the line
 * reconnects, and once back online the keyboard goes to what follows it, never to the page
 * (owner rule 2026-11-26: a refresh never loses the focus).
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';

import type { MailboxClientState } from '../mailbox-client';
import { MessageFeedback, type WorldMessagePanelProps } from '../WorldMessageFeedback';

vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

function stateOf(status: MailboxClientState['status']): MailboxClientState {
  return {
    mailbox: null,
    status,
    sending: 'idle',
    unread: 0,
    unreadByRecipient: {},
    operation: null,
  };
}

function propsOf(status: MailboxClientState['status'], onRetry = vi.fn()): WorldMessagePanelProps {
  return {
    lng: 'en',
    state: stateOf(status),
    participants: [],
    conversations: [],
    tokensVisible: false,
    canSend: true,
    draft: '',
    recipient: 'peer',
    consent: true,
    feedback: false,
    onDraft: vi.fn(),
    onRecipient: vi.fn(),
    onConsent: vi.fn(),
    onSubmit: vi.fn(),
    onTranslate: vi.fn(),
    onCheck: vi.fn(),
    onDiscard: vi.fn(),
    onRetry,
  };
}

function Conversation({ send = true, ...props }: WorldMessagePanelProps & { send?: boolean }) {
  return (
    <section aria-label="conversation">
      <button type="button">conversations</button>
      <MessageFeedback {...props} />
      <textarea aria-label="composer" />
      {send && <button type="button">send</button>}
    </section>
  );
}

it('keeps the focused Retry on screen, busy, while the line reconnects', () => {
  const onRetry = vi.fn();
  const view = render(<Conversation {...propsOf('unavailable', onRetry)} />);
  const retry = screen.getByRole('button', { name: 'common.retry' });
  retry.focus();
  fireEvent.click(retry);
  view.rerender(<Conversation {...propsOf('connecting', onRetry)} />);

  expect(onRetry).toHaveBeenCalledOnce();
  expect(screen.getByRole('button', { name: 'common.retry' })).toBe(retry);
  expect(retry).toHaveFocus();
  expect(retry).toHaveAttribute('aria-busy', 'true');
});

it('hands the keyboard to what follows the line once it is back, never into the composer', () => {
  const view = render(<Conversation {...propsOf('unavailable')} />);
  const retry = screen.getByRole('button', { name: 'common.retry' });
  retry.focus();
  fireEvent.click(retry);
  view.rerender(<Conversation {...propsOf('connecting')} />);
  view.rerender(<Conversation {...propsOf('online')} />);

  expect(screen.queryByRole('button', { name: 'common.retry' })).toBeNull();
  // A focus in the field would take words nobody meant for it, and raise a phone's keyboard.
  expect(screen.getByRole('textbox', { name: 'composer' })).not.toHaveFocus();
  expect(screen.getByRole('button', { name: 'send' })).toHaveFocus();
});

it('hands it to the conversation’s first control when nothing else follows the line', () => {
  const view = render(<Conversation send={false} {...propsOf('unavailable')} />);
  const retry = screen.getByRole('button', { name: 'common.retry' });
  retry.focus();
  fireEvent.click(retry);
  view.rerender(<Conversation send={false} {...propsOf('connecting')} />);
  view.rerender(<Conversation send={false} {...propsOf('online')} />);

  expect(screen.getByRole('button', { name: 'conversations' })).toHaveFocus();
});

it('moves no keyboard the Retry did not hold when the line comes back on its own', () => {
  const view = render(<Conversation {...propsOf('unavailable')} />);
  view.rerender(<Conversation {...propsOf('connecting')} />);
  view.rerender(<Conversation {...propsOf('online')} />);

  expect(screen.getByRole('textbox', { name: 'composer' })).not.toHaveFocus();
  expect(document.body).toHaveFocus();
});

it('says a line that went offline again, its Retry the same one all along', () => {
  const view = render(<Conversation {...propsOf('unavailable')} />);
  const retry = screen.getByRole('button', { name: 'common.retry' });
  fireEvent.click(retry);
  view.rerender(<Conversation {...propsOf('connecting')} />);
  expect(screen.getByRole('button', { name: 'common.retry' })).toBe(retry);
  expect(retry).toHaveAttribute('aria-busy', 'true');

  view.rerender(<Conversation {...propsOf('unavailable')} />);

  expect(screen.getByRole('button', { name: 'common.retry' })).toBe(retry);
  expect(retry).not.toHaveAttribute('aria-busy');
});
