'use client';

/**
 * The thread's side of a reply (ADR-381 amendment 2026-12-11): whether one of LIA's
 * messages can be answered now, the composer that takes it, which archived messages
 * the thread holds, and the way back to one of them.
 *
 * A context, not a prop on every bubble: the availability flips at each turn's start
 * and end, and a prop would re-render every message twice a turn; only the Reply
 * buttons and the sent quotes read it. The list provides it (`ChatMessageList`).
 */

import { createContext, useContext } from 'react';
import type { Message } from '@/types/chat';
import type { ReplyContextDraft } from '@/types/reply';

export interface ReplyThread {
  /** Whether a reply can be chosen now: LIA free, no question waiting, the API usable. */
  available: boolean;
  /** Hands one of LIA's messages to the composer; absent where no composer listens. */
  onReply?: (reply: ReplyContextDraft) => void;
  /** Whether an archived message is in the loaded thread. */
  isLoaded?: (messageDbId: string) => boolean;
  /** Brings an archived message into view, marks it and gives it the keyboard. */
  jumpTo?: (messageDbId: string) => boolean;
}

const ReplyThreadContext = createContext<ReplyThread>({ available: false });

export const ReplyThreadProvider = ReplyThreadContext.Provider;

/** The thread's reply side, or an unavailable one outside a thread. */
export function useReplyThread(): ReplyThread {
  return useContext(ReplyThreadContext);
}

/** How long the original stays marked once brought into view. */
const MARK_MS = 1600;

/**
 * The archived messages of a thread as one key, `dbId=clientId` pairs: it changes
 * when a message is archived or leaves, never on a token of the one being written.
 *
 * @param messages - The thread.
 * @returns The key.
 */
export function archivedIdsKey(messages: readonly Message[]): string {
  const pairs: string[] = [];
  for (const message of messages) {
    const id = message.metadata?.message_db_id;
    if (typeof id === 'string') pairs.push(`${id}=${message.id}`);
  }
  return pairs.join(' ');
}

/**
 * The archived messages a thread holds, by archived id: their ids in the page.
 *
 * @param key - {@link archivedIdsKey} of the thread.
 * @returns Archived id → page id.
 */
export function archivedClientIds(key: string): Map<string, string> {
  const clients = new Map<string, string>();
  for (const pair of key.split(' ')) {
    const at = pair.indexOf('=');
    if (at > 0) clients.set(pair.slice(0, at), pair.slice(at + 1));
  }
  return clients;
}

function prefersReducedMotion(): boolean {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
}

/**
 * Brings a message of the thread into view, marks it a moment and gives it the
 * keyboard, so the reader continues from it.
 *
 * @param container - The thread's element, holding one `[data-message-id]` per message.
 * @param clientId - The message's id in the page.
 * @returns Whether the message was there.
 */
export function revealMessage(container: HTMLElement | null, clientId: string): boolean {
  const wrappers = container?.querySelectorAll<HTMLElement>('[data-message-id]') ?? [];
  const original = Array.from(wrappers).find(wrapper => wrapper.dataset.messageId === clientId);
  if (!original) return false;
  original.scrollIntoView({
    block: 'center',
    behavior: prefersReducedMotion() ? 'auto' : 'smooth',
  });
  original.dataset.replyTarget = 'true';
  original.tabIndex = -1;
  original.focus({ preventScroll: true });
  window.setTimeout(() => {
    delete original.dataset.replyTarget;
  }, MARK_MS);
  return true;
}
