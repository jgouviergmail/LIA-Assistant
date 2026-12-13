import { describe, expect, it } from 'vitest';
import {
  REPLY_EXCERPT_MAX_CHARS,
  replyExcerpt,
  retryReply,
  retryReplyMetadata,
  withReplyContext,
  withReplyUserMetadata,
} from '../reply-context';
import type { BrowserContext, Message } from '@/types/chat';
import type { ReplyContextDraft } from '@/types/reply';

const reply: ReplyContextDraft = {
  message_id: '00000000-0000-4000-8000-0000000000a1',
  excerpt: 'Bonjour Jérôme. Tu as prévu de lui souhaiter une bonne journée ?',
};

function userMessage(metadata: Record<string, unknown>): Message {
  return { id: 'u', role: 'user', content: 'oui', timestamp: new Date(), metadata };
}

describe('the excerpt a reply shows of the message it answers', () => {
  it('is single-spaced plain text', () => {
    expect(replyExcerpt('**Bonjour Jérôme.**\n\nTon agenda   me rappelle un anniversaire.')).toBe(
      'Bonjour Jérôme. Ton agenda me rappelle un anniversaire.'
    );
    expect(replyExcerpt('<p>Pluie à <strong>18 h</strong>.</p>')).toBe('Pluie à 18 h.');
  });

  it('is bounded, cut at a word with an ellipsis', () => {
    const excerpt = replyExcerpt('Suite du rapport. '.repeat(40));
    expect(excerpt.length).toBeLessThanOrEqual(REPLY_EXCERPT_MAX_CHARS);
    expect(excerpt.endsWith('…')).toBe(true);
    expect(excerpt).not.toMatch(/\s…$/);
  });
});

describe('what a reply sends and shows', () => {
  it('names the message beside the context, never its words', () => {
    const context: BrowserContext = { viewport_width: 390 };
    expect(withReplyContext(context, reply)).toEqual({
      viewport_width: 390,
      reply_to: { version: 1, message_id: reply.message_id },
    });
    expect(withReplyContext(context)).toBe(context);
  });

  it('shows the quote on the sent bubble at once', () => {
    const message = userMessage({ run_id: 'r' });
    expect(withReplyUserMetadata(message, reply).metadata?.reply_to).toEqual({
      version: 1,
      ...reply,
    });
    expect(withReplyUserMetadata(message)).toBe(message);
  });

  it('keeps the reply for a retry of the failed turn, and only its own', () => {
    const pinned = retryReplyMetadata(userMessage({ reply_to: { version: 1, ...reply } }));
    expect(pinned).toEqual({ retryReply: reply });
    const error: Message = { ...userMessage({}), role: 'assistant', metadata: pinned };
    expect(retryReply(error)).toEqual(reply);
    expect(retryReplyMetadata(userMessage({}))).toEqual({});
    expect(retryReplyMetadata(undefined)).toEqual({});
    expect(retryReplyMetadata(userMessage({ reply_to: { message_id: 'not-a-uuid' } }))).toEqual({});
  });
});
