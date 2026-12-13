/**
 * The icon actions of LIA's answers show on hover or on selection (owner request 2026-12-12).
 *
 * jsdom draws nothing, so these tests pin what the stylesheet reads: which bubble is
 * selected (`data-selected`, one at a time, ended by a click elsewhere or Escape, never by
 * a control or a text selection), and which actions fold with the toolbar
 * (`data-bubble-toolbar`) or stay in sight — the named actions and what the turn did. The
 * reveal itself is proven in a browser (`e2e/smoke/chat-bubble-toolbar.spec.ts`).
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { fireEvent } from '@testing-library/react';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { makeMessage, makeUser } from '@/__tests__/factories';
import { usePsycheStore } from '@/stores/psycheStore';
import type { Message } from '@/types/chat';

const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));

import { ChatMessage } from '../ChatMessage';

const first = makeMessage({ id: 'a-1', content: 'Première réponse' });
const second = makeMessage({ id: 'a-2', content: 'Seconde réponse' });

function renderThread(messages: Message[] = [first, second], props = {}) {
  return renderWithProviders(
    <div>
      {messages.map(message => (
        <ChatMessage key={message.id} message={message} isUser={false} {...props} />
      ))}
      <button type="button">ailleurs</button>
    </div>
  );
}

/** The bubble that carries a message's words. */
function bubbleOf(words: string): HTMLElement {
  const bubble = screen.getByText(words).closest<HTMLElement>('[data-bubble-id]');
  if (!bubble) throw new Error(`no selectable bubble around « ${words} »`);
  return bubble;
}

const selected = (words: string) => bubbleOf(words).hasAttribute('data-selected');

beforeEach(() => {
  vi.clearAllMocks();
  usePsycheStore.getState().reset();
  useAuth.mockReturnValue({ user: makeUser({ tokens_display_enabled: false }) });
});

afterEach(() => {
  window.getSelection()?.removeAllRanges();
});

describe('an answer bubble is selected by a click on it', () => {
  it('selects the bubble clicked, and a second click lets it go', () => {
    renderThread();
    fireEvent.click(screen.getByText('Première réponse'));
    expect(selected('Première réponse')).toBe(true);
    expect(selected('Seconde réponse')).toBe(false);

    fireEvent.click(screen.getByText('Première réponse'));
    expect(selected('Première réponse')).toBe(false);
  });

  it('holds one bubble at a time: another click moves the selection', () => {
    renderThread();
    fireEvent.click(screen.getByText('Première réponse'));
    fireEvent.click(screen.getByText('Seconde réponse'));
    expect(selected('Première réponse')).toBe(false);
    expect(selected('Seconde réponse')).toBe(true);
  });

  it('ends with a click elsewhere on the page', () => {
    renderThread();
    fireEvent.click(screen.getByText('Première réponse'));
    fireEvent.click(screen.getByRole('button', { name: 'ailleurs' }));
    expect(selected('Première réponse')).toBe(false);
  });

  it('ends with Escape', () => {
    renderThread();
    fireEvent.click(screen.getByText('Première réponse'));
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(selected('Première réponse')).toBe(false);
  });

  it('is neither taken nor released by a control of the bubble', () => {
    renderThread();
    const [copy] = screen.getAllByRole('button', { name: 'chat.message.copy' });
    fireEvent.click(copy);
    expect(selected('Première réponse')).toBe(false);

    fireEvent.click(screen.getByText('Première réponse'));
    fireEvent.click(copy);
    expect(selected('Première réponse')).toBe(true);
  });

  it('is kept by a tap that misses an icon of its toolbar', () => {
    renderThread();
    fireEvent.click(screen.getByText('Première réponse'));
    const toolbar = bubbleOf('Première réponse').querySelector('[data-bubble-toolbar]');
    fireEvent.click(toolbar!.querySelector('.chat-bubble-toolbar-row')!);
    expect(selected('Première réponse')).toBe(true);
  });

  it('is not taken by a double click, which selects a word', () => {
    renderThread();
    fireEvent.click(screen.getByText('Première réponse'), { detail: 2 });
    expect(selected('Première réponse')).toBe(false);
  });

  it('is not taken when the click ends a text selection', () => {
    renderThread();
    const words = screen.getByText('Première réponse');
    const range = document.createRange();
    range.selectNodeContents(words);
    window.getSelection()?.addRange(range);
    fireEvent.click(words);
    expect(selected('Première réponse')).toBe(false);
  });

  it('never selects what the person wrote', () => {
    renderWithProviders(
      <ChatMessage message={makeMessage({ role: 'user', content: 'Ma question' })} isUser />
    );
    fireEvent.click(screen.getByText('Ma question'));
    expect(screen.getByText('Ma question').closest('[data-bubble-id]')).toBeNull();
  });
});

describe('what folds with the toolbar, and what stays in sight', () => {
  const toolbarOf = (words: string) =>
    bubbleOf(words).querySelector<HTMLElement>('[data-bubble-toolbar]');

  it('folds the icon actions of an answer', () => {
    // An archived answer: its feedback chips need the row it was archived as.
    renderThread([
      makeMessage({
        id: 'a-3',
        content: 'Une réponse à garder',
        metadata: { message_db_id: 'b5f0c1e2-3a4b-4c5d-8e6f-7a8b9c0d1e2f' },
      }),
    ]);
    const toolbar = toolbarOf('Une réponse à garder');
    expect(toolbar).not.toBeNull();
    for (const name of ['chat.message.copy', 'chat.message.download_md', 'chat.feedback.up']) {
      expect(toolbar!.contains(screen.getByRole('button', { name }))).toBe(true);
    }
  });

  it('keeps a named action in sight: retrying a failed turn is a deliberate act', () => {
    const failed = makeMessage({
      id: 'e-1',
      content: 'Connexion perdue.',
      metadata: { type: 'error', retryPrompt: 'Ma question' },
    });
    renderThread([failed], { onRetry: vi.fn() });
    const retry = screen.getByRole('button', { name: /chat\.message\.retry/ });
    expect(toolbarOf('Connexion perdue.')!.contains(retry)).toBe(false);
    expect(bubbleOf('Connexion perdue.').contains(retry)).toBe(true);
  });

  it('keeps what the turn did in sight, never folded (ADR-263)', () => {
    const acted = makeMessage({
      id: 'a-4',
      content: 'Rendez-vous ajouté.',
      performedEffects: [
        {
          labelKey: 'effects.labels.create_event',
          values: {},
          status: 'succeeded',
          toolName: 'create_event_tool',
        },
      ],
    });
    renderThread([acted]);
    const effects = screen.getByRole('region', { name: 'chat.effects.title' });
    expect(bubbleOf('Rendez-vous ajouté.').contains(effects)).toBe(true);
    expect(toolbarOf('Rendez-vous ajouté.')!.contains(effects)).toBe(false);
  });
});
