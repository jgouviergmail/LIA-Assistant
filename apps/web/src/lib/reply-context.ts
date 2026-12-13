/**
 * A reply to one of LIA's messages, as the page sends and shows it (ADR-381
 * amendment 2026-12-11).
 *
 * The send names the archived message (`context.reply_to`), never its words: the
 * server reads them and frames them for the model after the person's own. The page
 * keeps a short excerpt — in the composer's band, on the sent bubble at once, on the
 * error bubble that may retry the turn — which the archive replaces with its own.
 */

import { messageToPlainText } from '@/lib/message-clipboard';
import { searchPlainText } from '@/lib/search-excerpt';
import type { BrowserContext, Message } from '@/types/chat';
import type { ReplyContextDraft } from '@/types/reply';

/** The excerpt's ceiling, the server's `REPLY_EXCERPT_MAX_CHARS`. */
export const REPLY_EXCERPT_MAX_CHARS = 280;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * A message's beginning as one line of plain text, cut at a word with an ellipsis.
 *
 * @param content - The message as the chat holds it (Markdown or LIA's HTML).
 * @returns At most {@link REPLY_EXCERPT_MAX_CHARS} characters.
 */
export function replyExcerpt(content: string): string {
  const plain = searchPlainText(messageToPlainText(content));
  if (plain.length <= REPLY_EXCERPT_MAX_CHARS) return plain;
  const head = plain.slice(0, REPLY_EXCERPT_MAX_CHARS - 1);
  const atWord = head.includes(' ') ? head.slice(0, head.lastIndexOf(' ')) : head;
  return `${atWord.trimEnd()}…`;
}

/**
 * A reply the page itself wrote (optimistic metadata, a draft, a retry), or null.
 *
 * @param value - The stored value.
 * @returns The reply, when it names a message by a well-formed id.
 */
export function replyDraftOf(value: unknown): ReplyContextDraft | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null;
  if (!('message_id' in value) || !('excerpt' in value)) return null;
  const { message_id: id, excerpt } = value;
  if (typeof id !== 'string' || !UUID.test(id) || typeof excerpt !== 'string') return null;
  return { message_id: id, excerpt: excerpt.slice(0, REPLY_EXCERPT_MAX_CHARS) };
}

/** The browser context of a send, naming the message it replies to. */
export function withReplyContext(
  context: BrowserContext,
  reply?: ReplyContextDraft
): BrowserContext {
  return reply ? { ...context, reply_to: { version: 1, message_id: reply.message_id } } : context;
}

/** The sent bubble, showing at once what it replies to. */
export function withReplyUserMetadata(message: Message, reply?: ReplyContextDraft): Message {
  return reply
    ? { ...message, metadata: { ...message.metadata, reply_to: { version: 1, ...reply } } }
    : message;
}

/** What an error bubble keeps of its turn's reply, for its retry. */
export function retryReplyMetadata(userMessage?: Message): Record<string, unknown> {
  const reply = replyDraftOf(userMessage?.metadata?.reply_to);
  return reply ? { retryReply: reply } : {};
}

/** The reply an error bubble's retry sends again. */
export function retryReply(message: Message): ReplyContextDraft | undefined {
  return replyDraftOf(message.metadata?.retryReply) ?? undefined;
}
