/**
 * BrowserScreenshotOverlay — the screenshot image, title and URL truncation.
 */

import { createInstance } from 'i18next';
import { beforeEach, describe, it, expect, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { BrowserScreenshotOverlay } from '../BrowserScreenshotOverlay';

const language = createInstance();
await language.init({
  lng: 'en',
  interpolation: { escapeValue: false },
  resources: { en: { translation: en }, fr: { translation: fr } },
});
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));

beforeEach(async () => {
  await language.changeLanguage('en');
});

describe('BrowserScreenshotOverlay', () => {
  it('renders the screenshot image and title', () => {
    renderWithProviders(
      <BrowserScreenshotOverlay
        screenshot={{ url: 'https://example.com', title: 'Example', image_base64: 'AAAA' }}
      />
    );
    const img = screen.getByRole('img', { name: 'Example' });
    expect(img).toHaveAttribute('src', 'data:image/jpeg;base64,AAAA');
    expect(screen.getByText('Example')).toBeInTheDocument();
  });

  it('truncates a long URL to 57 chars plus an ellipsis', () => {
    const url = 'https://example.com/' + 'a'.repeat(80);
    renderWithProviders(
      <BrowserScreenshotOverlay screenshot={{ url, title: 'T', image_base64: 'AAAA' }} />
    );
    expect(screen.getByText(url.slice(0, 57) + '...')).toBeInTheDocument();
  });

  it.each([
    ['en', 'Screenshot of the page LIA is browsing'],
    ['fr', 'Capture d’écran de la page que LIA consulte'],
  ])('names an untitled page’s screenshot in the reader’s language (%s)', async (lng, name) => {
    await language.changeLanguage(lng);
    renderWithProviders(
      <BrowserScreenshotOverlay
        screenshot={{ url: 'https://example.com', title: '', image_base64: 'AAAA' }}
      />
    );
    expect(screen.getByRole('img', { name })).toBeInTheDocument();
  });
});
