// @vitest-environment node
/** Chat initialization is independent of browser storage. */
import { expect, it } from 'vitest';
import { createInitialState } from '@/reducers/chat-reducer';
import { initialChatState } from '@/types/chat-state';
it('creates the chat in SSR without any browser global', () => {
  expect(typeof window).toBe('undefined');
  expect(createInitialState()).toEqual(initialChatState);
});
