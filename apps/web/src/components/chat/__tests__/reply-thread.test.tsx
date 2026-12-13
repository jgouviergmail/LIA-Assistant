/**
 * The thread's side of a reply (ADR-381 amendment 2026-12-11): which archived
 * messages are on screen, and the way back to one — brought into view, marked, and
 * given the keyboard, so the reader continues from it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { makeMessage } from '@/__tests__/factories';
import { archivedClientIds, archivedIdsKey, revealMessage } from '../reply-thread';

const ORIGINAL = '00000000-0000-4000-8000-0000000000a1';

const messages = [
  makeMessage({ id: 'client-1', role: 'assistant', metadata: { message_db_id: ORIGINAL } }),
  makeMessage({ id: 'client-2', role: 'user', metadata: {} }),
];

describe('the archived messages a thread holds', () => {
  it('maps each archived id to its message in the page', () => {
    const clients = archivedClientIds(archivedIdsKey(messages));
    expect(clients.get(ORIGINAL)).toBe('client-1');
    expect(clients.size).toBe(1);
  });

  it('keys the archived messages only, never a message still being written', () => {
    const streaming = makeMessage({ id: 'client-3', role: 'assistant', metadata: {} });
    expect(archivedIdsKey([...messages, streaming])).toBe(archivedIdsKey(messages));
    expect(archivedClientIds('').size).toBe(0);
  });
});

describe('revealMessage', () => {
  let container: HTMLDivElement;
  beforeEach(() => {
    vi.useFakeTimers();
    container = document.createElement('div');
    for (const id of ['client-1', 'client-2']) {
      const wrapper = document.createElement('div');
      wrapper.dataset.messageId = id;
      wrapper.textContent = id;
      container.append(wrapper);
    }
    document.body.append(container);
    Element.prototype.scrollIntoView = vi.fn();
  });
  afterEach(() => {
    container.remove();
    vi.useRealTimers();
  });

  it('brings the message into view, marks it a moment and gives it the keyboard', () => {
    expect(revealMessage(container, 'client-1')).toBe(true);
    const original = container.querySelector<HTMLElement>('[data-message-id="client-1"]')!;
    expect(original.scrollIntoView).toHaveBeenCalled();
    expect(original).toHaveAttribute('data-reply-target', 'true');
    expect(original).toHaveFocus();
    vi.runAllTimers();
    expect(original).not.toHaveAttribute('data-reply-target');
  });

  it('answers false for a message the page does not hold', () => {
    expect(revealMessage(container, 'client-9')).toBe(false);
    expect(revealMessage(null, 'client-1')).toBe(false);
  });
});
