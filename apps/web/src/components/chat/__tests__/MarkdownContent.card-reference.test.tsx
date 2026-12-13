/** The backend reference contract survives the real Markdown sanitizer. */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { render } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { MarkdownContent } from '../MarkdownContent';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'en' } }),
}));

interface Reference {
  id: string;
  language: string;
  html: string;
}

const references: Reference[] = JSON.parse(
  readFileSync(
    join(process.cwd(), '../api/tests/unit/domains/agents/display/card_reference_corpus.json'),
    'utf8'
  )
);

const domainFacts: Record<string, string[]> = {
  mcps: ['MCP_LAST_DESCRIPTION', 'Alternate received title', 'MCP_LAST_NESTED', 'Received field 8'],
  weathers: ['18°C'],
  emails: ['Votre réservation est confirmée.'],
  routes: ['Gare de Lyon Part-Dieu'],
  places: ['Le Jardin des Saveurs'],
  locations: ['Place Bellecour, 69002 Lyon', '45.7578', '4.832'],
  tasks: ['Dernière note : billets et confirmation.', 'Étape 13'],
  contacts: ['camille4@example.test'],
  events: ['participant13@example.test'],
  files: ["Dernière ligne : rendez-vous à l'accueil."],
  calendars: ['Voyage à Lyon'],
  reminders: ['REMINDER_COMPLETE_CONTENT', '2027', 'Europe/Paris'],
  hues: ['Lampe du bureau', '0%'],
  tickets: ['Préparer la visite', 'LIA'],
  wikipedia: ['LAST_ARTICLE_FACT', 'Category 6', 'Last supplied section'],
  perplexity: ['RECEIVED_QUESTION', 'RESEARCH_LAST_FACT', 'source8.example.test'],
  braves: ['LAST_NEWS_FACT', '2 hours ago'],
  web_search: ['LAST_UNIFIED_FACT_7', 'Related question 6'],
  // The Media section's cards (lots F-K): a broadcast and the guide's night news; four films.
  broadcasts: ['Le Bureau des légendes', 'Journal de la nuit', 'Guide public'],
  films: ['Matrix', 'Keanu Reeves', 'Les Enfants du paradis', 'TMDB'],
  // A prepared article in the reader's language: its title and its source, never its body.
  news: ['Lyon ouvre une nouvelle ligne de tramway vers le Grand Parc', "Journal de la Presqu'île"],
};

function expectedDomains(id: string): string[] {
  // One card per item: the guide's two broadcasts, and the cinema's four films (listed, read
  // whole, unrated, kept).
  if (id === 'broadcasts') return ['broadcasts', 'broadcasts'];
  if (id === 'films') return ['films', 'films', 'films', 'films'];
  if (id === 'native_details') return ['hues', 'contacts', 'calendars', 'events', 'tickets'];
  if (id === 'microsoft') return ['tasks', 'events', 'calendars'];
  if (id === 'mcp_details') return ['mcps'];
  if (id === 'research_details') return ['wikipedia', 'perplexity', 'braves', 'web_search'];
  if (id === 'mixed') return ['weathers', 'emails', 'routes', 'places'];
  if (id === 'details') return ['tasks', 'contacts', 'events', 'files', 'calendars'];
  if (id === 'snapshots') return ['hues', 'tickets'];
  if (id === 'gallery') return ['places'];
  if (id === 'place_details') return ['places'];
  if (id === 'route_details') return ['routes'];
  if (id === 'weather_details') return ['weathers'];
  return [id];
}

function assertEnvelopeFacts(container: HTMLElement) {
  // Every selected mail is in view: no « See more (n) » fold (owner request 2026-11-25).
  expect(container.querySelector('details.lia-card-collection')).toBeNull();
  expect(container.querySelectorAll('.lia-email')).toHaveLength(10);
  for (let index = 1; index <= 10; index++) {
    expect(container).toHaveTextContent(`EMAIL_COMPLETE_BODY_${index}`);
  }
  expect(container.querySelectorAll('.lia-event__participant')).toHaveLength(7);
  expect(container).toHaveTextContent('EVENT_COMPLETE_DESCRIPTION');
}

/**
 * A film's reading keeps its language through the sanitizer, so that a voice reads it in it; the
 * note saying it is in another language is kept for every reader but the French one.
 */
function assertFilmReading(reference: Reference, container: HTMLElement) {
  if (reference.id !== 'films') return;
  expect(container.querySelector('.lia-film__synopsis')).toHaveAttribute('lang', 'fr');
  expect(container.querySelectorAll('.lia-film__overview-note')).toHaveLength(
    reference.language === 'fr' ? 0 : 1
  );
}

function assertDomainFacts(reference: Reference, container: HTMLElement) {
  if (reference.id === 'enveloppes') {
    assertEnvelopeFacts(container);
    return;
  }
  const domains = expectedDomains(reference.id);
  expect(container.querySelectorAll('.lia-card')).toHaveLength(domains.length);
  const text = container.textContent ?? '';
  if (reference.id === 'native_details') {
    for (const fact of [
      '4000 K',
      'Garden keeper',
      'Received pronunciation',
      '22 Garden Street',
      'garden@example.test',
      '0.3',
      '0.4',
      'Original garden',
      'My garden',
      'Alternate video',
      '123456',
      'LAST_DESCRIPTION',
      'LAST_COMMENT',
      'Step one',
      '0 €',
    ])
      expect(text).toContain(fact);
    expect(container.querySelector('meter')).toHaveAttribute('value', '0');
    expect(container.querySelector('meter')).toHaveAttribute('min', '0');
    expect(container.querySelector('meter')).toHaveAttribute('max', '100');
    expect(container.querySelector('meter')?.getAttribute('aria-label')).toBeTruthy();
    expect(text).not.toContain('PROVIDER_ID_NOT_DISPLAYED');
    return;
  }
  if (reference.id === 'microsoft') {
    for (const fact of [
      'Préparer la visite',
      'Design',
      'Accessibilité',
      'Visite du jardin',
      '12',
      'Calendrier de l’équipe',
      'Accès vérifiés',
      'Prévenir les bénévoles',
    ]) {
      expect(text).toContain(fact);
    }
    expect(container.querySelector('progress')).toHaveAttribute('value', '1');
    expect(container.querySelector('progress')).toHaveAttribute('max', '2');
    return;
  }
  for (const domain of domains) {
    const facts =
      reference.id === 'weather_details'
        ? ['0°C', '9 km/h', '1008 hPa', '1.5 mm / 3 h']
        : reference.id === 'route_details'
          ? ['Place Bellecour', 'Gare de Vaise', 'M D', 'OTHER_RECEIVED_JOURNEY']
          : domainFacts[domain];
    for (const fact of facts) expect(text).toContain(fact);
  }
  assertFilmReading(reference, container);
  const progress = container.querySelector('progress');
  if (domains.includes('tasks')) {
    expect(progress).toHaveAttribute('value', '6');
    expect(progress).toHaveAttribute('max', '13');
    expect(progress?.getAttribute('aria-label')).toBeTruthy();
  }
}

describe('backend card reference contract', () => {
  it.each(references)('$language $id keeps facts, safe links and native disclosures', reference => {
    const { container } = render(<MarkdownContent content={reference.html} />);
    assertDomainFacts(reference, container);
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('[onclick], [onerror]')).toBeNull();
    expect(container.querySelector('[data-card-version="2"]')).not.toBeNull();
    for (const summary of container.querySelectorAll('summary')) {
      expect(summary.textContent?.trim().length).toBeGreaterThan(0);
      expect(summary.parentElement?.tagName).toBe('DETAILS');
    }
    for (const link of container.querySelectorAll('a')) {
      expect(link.getAttribute('href')).not.toMatch(/^javascript:/i);
    }
  });
});
