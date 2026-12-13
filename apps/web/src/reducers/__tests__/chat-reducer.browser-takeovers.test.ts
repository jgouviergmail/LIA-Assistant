import { describe, expect, it } from 'vitest';
import { chatReducer } from '@/reducers/chat-reducer';
import { initialChatState, type ChatState } from '@/types/chat-state';
import { deepFreeze } from '@/__tests__/deep-freeze';

describe('a page handed to the person rides with its answer (ADR-403)', () => {
  it('carries the takeover cards into the live message, as the archive does', () => {
    const cards = [
      {
        takeover_id: 't-1',
        site: 'example.org',
        reason: 'sign_in' as const,
        expires_at: '2999-01-01T00:00:00Z',
      },
    ];
    const state: ChatState = deepFreeze({
      ...structuredClone(initialChatState),
      messages: [{ id: 'answer', role: 'assistant', content: 'Sign in', timestamp: new Date() }],
    });

    const result = chatReducer(state, {
      type: 'STREAM_DONE',
      payload: { messageId: 'answer', metadata: { browser_takeovers: cards } },
    });

    expect(result.messages[0].metadata?.browser_takeovers).toEqual(cards);
    expect(state.messages[0].metadata).toBeUndefined();
  });
});
