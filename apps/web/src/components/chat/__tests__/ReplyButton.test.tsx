/**
 * « Répondre » under one of LIA's answers (ADR-381 amendment 2026-12-11): an icon
 * named in the person's language, at hand whenever a reply can be sent, kept in
 * place — refusing, never removed — while LIA works or a question waits.
 */
import { createInstance } from 'i18next';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { makeMessage } from '@/__tests__/factories';

import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { ReplyButton } from '../ReplyButton';
import { ReplyThreadProvider, type ReplyThread } from '../reply-thread';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const ARCHIVED = '00000000-0000-4000-8000-0000000000a1';

function answer(metadata: Record<string, unknown> = { message_db_id: ARCHIVED }) {
  return makeMessage({
    role: 'assistant',
    content: '**Bonjour Jérôme.** Tu as prévu de lui souhaiter une bonne journée ?',
    metadata,
  });
}

function renderIn(thread: ReplyThread, metadata?: Record<string, unknown>) {
  return renderWithProviders(
    <ReplyThreadProvider value={thread}>
      <ReplyButton message={answer(metadata)} />
    </ReplyThreadProvider>
  );
}

describe('ReplyButton', () => {
  it.each([
    ['en', 'Reply'],
    ['fr', 'Répondre'],
  ] as const)('is named in %s and hands the message to the composer', async (lng, name) => {
    await language.changeLanguage(lng);
    const onReply = vi.fn();
    const { user } = renderIn({ available: true, onReply });
    await user.click(screen.getByRole('button', { name }));
    expect(onReply).toHaveBeenCalledWith({
      message_id: ARCHIVED,
      excerpt: 'Bonjour Jérôme. Tu as prévu de lui souhaiter une bonne journée ?',
    });
  });

  it('stays in place while a reply cannot be sent, refusing and keeping the focus', async () => {
    await language.changeLanguage('en');
    const onReply = vi.fn();
    const { user } = renderIn({ available: false, onReply });
    const button = screen.getByRole('button', { name: 'Reply' });
    expect(button).toHaveAttribute('aria-disabled', 'true');
    expect(button).toHaveAccessibleDescription(
      'You can reply once LIA has finished and no question is waiting for your answer'
    );
    await user.click(button);
    expect(onReply).not.toHaveBeenCalled();
    expect(button).toHaveFocus();
  });

  it.each([
    ['a chat with no composer', { available: true }, { message_db_id: ARCHIVED }],
    ['a message never archived', { available: true, onReply: vi.fn() }, {}],
    [
      "a contact's relayed message, whose own Reply answers the contact",
      { available: true, onReply: vi.fn() },
      { message_db_id: ARCHIVED, type: 'proactive_peer_message', sender_name: 'Marie' },
    ],
  ])('is absent from %s', (_case, thread, metadata) => {
    renderIn(thread, metadata);
    expect(screen.queryByRole('button')).toBeNull();
  });
});
