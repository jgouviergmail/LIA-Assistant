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
          <MediaWorkHeading
            workKey="movie:1"
            title="The whole work title"
            originalTitle="Original work"
          />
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

describe('a work drawn in place of another, in an open sheet', () => {
  function sheet(workKey: string, title: string) {
    return (
      <Dialog open>
        <DialogContent>
          <MediaWorkHeading key={workKey} workKey={workKey} title={title} />
          <div style={{ height: 2000 }} />
        </DialogContent>
      </Dialog>
    );
  }

  it('starts the sheet again at its top, its title holding the keyboard the poster held', () => {
    const { rerender } = renderWithProviders(sheet('movie:1', 'First work'));
    const dialog = screen.getByRole('dialog');
    dialog.scrollTop = 900;
    // The pressed poster left with the work it showed: the keyboard is nowhere.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();

    rerender(sheet('movie:2', 'Second work'));

    expect(dialog.scrollTop).toBe(0);
    expect(document.activeElement).toBe(screen.getByRole('heading', { name: 'Second work' }));
  });

  it('leaves the sheet alone when it opens, or draws the same work again', () => {
    const { rerender } = renderWithProviders(sheet('movie:1', 'First work'));
    const dialog = screen.getByRole('dialog');
    const opened = document.activeElement;
    dialog.scrollTop = 300;

    rerender(sheet('movie:1', 'First work'));

    expect(dialog.scrollTop).toBe(300);
    expect(document.activeElement).toBe(opened);
    expect(document.activeElement).not.toBe(screen.getByRole('heading', { name: 'First work' }));
  });
});
