/** Shared detail semantics retain the full title and announce external trailer navigation. */
import { createInstance } from 'i18next';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { MediaWorkHeading } from '../MediaWorkHeading';
import { MediaTrailerButton } from '../MediaTrailerButton';
import { filmDetail } from './fixtures';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en }, fr: { translation: fr } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

describe('shared work details', () => {
  it.each([
    {
      lng: 'en',
      original: 'Original title: Original work',
      trailer: 'Watch the trailer Opens on YouTube',
    },
    {
      lng: 'fr',
      original: /^Titre original\s: Original work$/,
      trailer: "Voir la bande-annonce S'ouvre sur YouTube",
    },
  ])('names the detail and external action in $lng', async ({ lng, original, trailer }) => {
    await language.changeLanguage(lng);
    const source = filmDetail().trailer;
    if (!source) throw new Error('Trailer fixture required');
    renderWithProviders(
      <Dialog open>
        <DialogContent>
          <MediaWorkHeading title="The whole work title" originalTitle="Original work" />
          <MediaTrailerButton trailer={source} />
        </DialogContent>
      </Dialog>
    );
    const dialog = screen.getByRole('dialog', { name: 'The whole work title' });
    expect(dialog).toHaveAccessibleDescription(original);
    const link = within(dialog).getByRole('link', { name: trailer });
    expect(link).toHaveAttribute('href', source.url);
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });
});
