/**
 * The integrations section, rendered through its real words: a heading and its subtitle, a
 * constellation kept from assistive technologies, one card per family naming each service it
 * lists, the floor of Composio's catalogue, the way back from a person's devices, the open
 * standards and what the marks are.
 */

import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import en from '../../../../../locales/en/translation.json';
import fr from '../../../../../locales/fr/translation.json';

vi.mock('@/i18n', async () => {
  const { createInstance } = await import('i18next');
  const resources = {
    fr: { translation: (await import('../../../../../locales/fr/translation.json')).default },
    en: { translation: (await import('../../../../../locales/en/translation.json')).default },
  };
  const instance = createInstance();
  await instance.init({ lng: 'fr', resources, interpolation: { escapeValue: false } });
  return { initI18next: async (lng: string) => ({ t: instance.getFixedT(lng) }) };
});

import { LANDING_STATS } from '../../constants';
import { INTEGRATION_FAMILY_IDS, serviceName, servicesOf } from '../integrations-data';
import { IntegrationsSection } from '../IntegrationsSection';

describe('IntegrationsSection', () => {
  it('opens on its heading and subtitle, under its own anchor', async () => {
    render(await IntegrationsSection({ lng: 'fr' }));
    const words = fr.landing.integrations;
    const section = screen.getByRole('region', { name: words.title });
    expect(section).toHaveAttribute('id', 'integrations');
    expect(within(section).getByRole('heading', { level: 2 })).toHaveTextContent(words.title);
    // The DOM's text is read with its spaces collapsed (a narrow no-break space groups « 2 000 »).
    expect(within(section).getByText(words.sub.replace(/\s+/g, ' '))).toBeInTheDocument();
  });

  it('keeps the constellation for the eye and names every service in its family’s list', async () => {
    render(await IntegrationsSection({ lng: 'en' }));
    const words = en.landing.integrations;
    const section = screen.getByRole('region', { name: words.title });
    expect(section.querySelector('figure')).toHaveAttribute('aria-hidden', 'true');
    for (const family of INTEGRATION_FAMILY_IDS) {
      const title = words[family].title;
      expect(within(section).getByRole('heading', { level: 3, name: title })).toBeInTheDocument();
      const list = within(section).getByRole('list', {
        name: words.list_label.replace('{{family}}', title),
      });
      const names = within(list)
        .getAllByRole('listitem')
        .map(item => item.textContent?.trim());
      expect(names).toEqual(servicesOf(family).map(service => serviceName(service, 'en')));
    }
  });

  it('spells a product the way its vendor names it in the page’s language', async () => {
    render(await IntegrationsSection({ lng: 'fr' }));
    expect(screen.getAllByText('Google Agenda').length).toBeGreaterThan(0);
    expect(screen.queryByText('Google Calendar')).not.toBeInTheDocument();
  });

  it('quotes Composio’s catalogue as a floor, formatted in the page’s language', async () => {
    render(await IntegrationsSection({ lng: 'en' }));
    const figure = `${LANDING_STATS.composioApps.toLocaleString('en')}+`;
    expect(screen.getByText(figure)).toBeInTheDocument();
    expect(screen.getByText(en.landing.integrations.composio.stat_label)).toBeInTheDocument();
  });

  it('says the way back from a person’s devices, the standards and what the marks are', async () => {
    render(await IntegrationsSection({ lng: 'fr' }));
    const words = fr.landing.integrations;
    expect(
      screen.getByRole('heading', { level: 3, name: words.devices.title })
    ).toBeInTheDocument();
    expect(screen.getByText(words.devices.body)).toBeInTheDocument();
    expect(screen.getByText(words.standards_label)).toBeInTheDocument();
    expect(screen.getByText('MCP')).toBeInTheDocument();
    expect(screen.getByText(words.note)).toBeInTheDocument();
    for (const image of Array.from(document.querySelectorAll('img'))) {
      expect(image).toHaveAttribute('alt', '');
    }
  });

  it('loads every mark lazily, so React preloads none of them at the top of the presentation', async () => {
    // React's server renderer hints every eager <img> as a preload in the page's head: the
    // section lies far below the fold of the full presentation, which preloads no image
    // (blog-illustration-loading).
    render(await IntegrationsSection({ lng: 'en' }));
    const images = Array.from(document.querySelectorAll('img'));
    expect(images.length).toBeGreaterThan(2);
    for (const image of images) {
      expect(image).toHaveAttribute('loading', 'lazy');
    }
  });
});
