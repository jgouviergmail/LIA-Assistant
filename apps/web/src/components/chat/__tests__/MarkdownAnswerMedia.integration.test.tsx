/**
 * The media an answer places reach the person through the whole Markdown pipeline (2026-12-11).
 *
 * The block is the server's own HTML (`components/media_block.render_media_block`): it
 * must survive the sanitizer, be upgraded by the presentation map, and speak the person's
 * language with the real catalogues.
 */

import { screen } from '@testing-library/react';
import { createInstance } from 'i18next';
import { I18nextProvider, initReactI18next } from 'react-i18next';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '@/__tests__/test-utils';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import { MarkdownContent } from '../MarkdownContent';

vi.mock('react-i18next', async original => original<typeof import('react-i18next')>());

const PHOTO = 'https://images.example.test/trail.jpg';
const TRAIL = 'https://www.example.test/trail/1';
const VIDEO = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ';

const wire = JSON.stringify({
  version: 1,
  items: [
    { kind: 'image', src: PHOTO, link: TRAIL, caption: 'Tour du Mont Blanc' },
    {
      kind: 'video',
      src: 'https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg',
      link: VIDEO,
      caption: 'Five days',
    },
  ],
  omitted: 2,
  cut: false,
});

/** The block as the server writes it: its attribute escaped, its fallback static. */
const block =
  `<div class="lia-media" data-media-set="${wire.replaceAll('"', '&quot;')}">` +
  `<ul class="lia-media__fallback"><li><a href="${TRAIL}" target="_blank" ` +
  `rel="noopener noreferrer"><img src="${PHOTO}" alt="Tour du Mont Blanc">` +
  `Tour du Mont Blanc</a></li></ul></div>`;

async function view(language: 'en' | 'fr') {
  const i18n = createInstance();
  await i18n.use(initReactI18next).init({
    lng: language,
    fallbackLng: false,
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
  return renderWithProviders(
    <I18nextProvider i18n={i18n}>
      <MarkdownContent content={`<p>Two trails.</p>${block}`} />
    </I18nextProvider>
  );
}

describe('MCP media through the Markdown pipeline', () => {
  it('upgrades the server block into tiles that speak English', async () => {
    await view('en');

    expect(
      await screen.findByRole('button', { name: 'Enlarge the picture: Tour du Mont Blanc' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: 'Watch “Five days” on youtube.com (opens a new tab)' })
    ).toHaveAttribute('href', VIDEO);
    expect(screen.getByText('2 more pictures or videos not shown.')).toBeInTheDocument();
  });

  it('speaks French with the same block', async () => {
    await view('fr');

    expect(
      await screen.findByRole('button', { name: "Agrandir l'image : Tour du Mont Blanc" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: 'Regarder « Five days » sur youtube.com (nouvel onglet)' })
    ).toBeInTheDocument();
    expect(screen.getByText('2 autres images ou vidéos non affichées.')).toBeInTheDocument();
  });
});
