import { describe, expect, it } from 'vitest';
import { chatReducer } from '../chat-reducer';
import { initialChatState } from '@/types/chat-state';
import type { Message } from '@/types/chat';

const reply = { message_id: '00000000-0000-4000-8000-0000000000a1', excerpt: 'Tu as prévu ?' };

describe('chatReducer — a failed reply keeps the message it answered for its retry', () => {
  it.each(['SSE_ERROR', 'STREAM_ERROR'] as const)(
    'pins the reply on %s without borrowing another turn',
    type => {
      const user: Message = {
        id: 'u',
        role: 'user',
        content: 'oui, ce soir',
        timestamp: new Date(),
        metadata: { reply_to: { version: 1, ...reply } },
      };
      const state = { ...structuredClone(initialChatState), messages: [user] };
      const next = chatReducer(state, { type, payload: { error: 'Failed' } });
      expect(next.messages.at(-1)?.metadata?.retryReply).toEqual(reply);
      const another: Message = { ...user, id: 'u2', content: 'Unrelated', metadata: {} };
      const later = chatReducer(
        { ...state, messages: [user, another] },
        { type, payload: { error: 'Failed' } }
      );
      expect(later.messages.at(-1)?.metadata?.retryReply).toBeUndefined();
    }
  );
});
