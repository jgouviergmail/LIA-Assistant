/**
 * The band above the composer while the person answers one of LIA's messages
 * (ADR-381 amendment 2026-12-11): what is answered, said in the person's language,
 * and a cross that takes it away.
 */
import { createInstance } from 'i18next';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';

import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { ReplyContextChip } from '../ReplyContextChip';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

const reply = {
  message_id: '00000000-0000-4000-8000-0000000000a1',
  excerpt: 'Bonjour Jérôme. Tu as prévu de lui souhaiter une bonne journée ?',
};

describe('ReplyContextChip', () => {
  it.each([
    ['en', 'Replying to LIA', 'Stop replying to this message'],
    ['fr', 'En réponse à LIA', 'Ne plus répondre à ce message'],
  ] as const)('says what is answered and names its cross in %s', async (lng, title, remove) => {
    await language.changeLanguage(lng);
    const onRemove = vi.fn();
    renderWithProviders(<ReplyContextChip reply={reply} onRemove={onRemove} />);

    expect(screen.getByRole('group', { name: title })).toBeInTheDocument();
    expect(screen.getByText(title)).toBeInTheDocument();
    expect(screen.getByText(reply.excerpt)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: remove }));
    expect(onRemove).toHaveBeenCalledOnce();
  });

  it('renders nothing without a reply', () => {
    renderWithProviders(<ReplyContextChip reply={null} onRemove={() => undefined} />);
    expect(screen.queryByRole('group')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });
});
