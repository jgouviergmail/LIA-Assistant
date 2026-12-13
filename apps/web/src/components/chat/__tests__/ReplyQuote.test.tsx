/**
 * What a sent reply answered, on the person's own bubble (ADR-381 amendment
 * 2026-12-11): the excerpt the archive kept, a way back to the original when it is
 * in the thread, nothing at all on a message that answered nothing.
 */
import { createInstance } from 'i18next';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';

import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { ReplyQuote } from '../ReplyQuote';
import { ReplyThreadProvider, type ReplyThread } from '../reply-thread';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const ARCHIVED = '00000000-0000-4000-8000-0000000000a1';
const metadata = {
  reply_to: {
    version: 1,
    message_id: ARCHIVED,
    written_at: '2026-12-11T08:02:00+00:00',
    excerpt: 'Bonjour Jérôme. Tu as prévu de lui souhaiter une bonne journée ?',
  },
};

function renderIn(thread: ReplyThread, value: Record<string, unknown> = metadata) {
  return renderWithProviders(
    <ReplyThreadProvider value={thread}>
      <ReplyQuote metadata={value} />
    </ReplyThreadProvider>
  );
}

describe('ReplyQuote', () => {
  it.each([
    ['en', 'In reply to', 'Go back to the original message'],
    ['fr', 'En réponse à', 'Revenir au message d’origine'],
  ] as const)('leads back to the loaded original in %s', async (lng, label, back) => {
    await language.changeLanguage(lng);
    const jumpTo = vi.fn(() => true);
    const { user } = renderIn({ available: true, isLoaded: () => true, jumpTo });
    const quote = screen.getByRole('button', { name: new RegExp(label) });
    expect(quote).toHaveAccessibleName(expect.stringContaining(metadata.reply_to.excerpt));
    expect(quote).toHaveAccessibleName(expect.stringContaining(back));
    await user.click(quote);
    expect(jumpTo).toHaveBeenCalledWith(ARCHIVED);
  });

  it('says what it answered without a way back when the original is not in the thread', async () => {
    await language.changeLanguage('en');
    renderIn({ available: true, isLoaded: () => false, jumpTo: vi.fn() });
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByText(metadata.reply_to.excerpt)).toBeInTheDocument();
    expect(screen.getByText('In reply to')).toBeInTheDocument();
  });

  it('renders nothing on a message that answered nothing', () => {
    renderIn({ available: true }, {});
    expect(screen.queryByText('In reply to')).toBeNull();
  });
});
