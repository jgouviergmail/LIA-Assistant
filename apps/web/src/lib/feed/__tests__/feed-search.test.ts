/**
 * Searching the feed (ADR-422 amendment 2026-12-17): a card is found by the words it SHOWS —
 * its kind's name, its title, its facts and badges in the application's language, its excerpt,
 * the names of its sources — folded as every search of the application folds them, the words in
 * the order typed. The real locales: the words under test are the words the page shows.
 */
import { createInstance, type TFunction } from 'i18next';
import { beforeAll, describe, expect, it } from 'vitest';

import fr from '../../../../locales/fr/translation.json';
import type { FeedCard } from '@/lib/feed/schemas';
import { foundKeys, searchIndex } from '@/lib/feed/search';
import { feedCardKey } from '@/lib/feed/view';
import type { WhenContext } from '@/lib/feed/when';

let t: TFunction;

beforeAll(async () => {
  const instance = createInstance();
  await instance.init({
    lng: 'fr',
    resources: { fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
  t = instance.t;
});

function ctx(): WhenContext {
  return { t, language: 'fr', zone: 'Europe/Paris', now: new Date('2026-12-17T09:00:00Z') };
}

function card(kind: FeedCard['kind'], key: string, over: Partial<FeedCard> = {}): FeedCard {
  return {
    kind,
    item_key: key,
    variant: null,
    occurred_at: null,
    title: '',
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: '2026-12-17T08:00:00Z',
    ...over,
  };
}

const MEETING = card('meeting', 'm-1', { title: 'RÉUNION budgétaire du trimestre' });
const MAIL = card('email', 'ma:1', {
  title: 'Contrat à signer',
  facts: [
    {
      label_key: 'mail',
      values: { sender: 'Émile Zola', received_at: null, answered_at: '2026-12-17T07:00:00Z' },
    },
  ],
});
const INTEREST = card('interest', 'i-1', {
  title: 'Les trains de nuit reviennent',
  excerpt: 'Trois lignes européennes rouvrent au printemps.',
  links: [{ label: 'Le Monde diplomatique', url: 'https://example.org/trains' }],
});
const WEATHER = card('weather', 'w-1', { title: 'Pluie forte attendue' });
const NEWS = card('news', 'n-1', {
  title: 'Une enquête auprès de 12 000 personnes',
  facts: [{ label_key: 'news', values: { source: 'Public Science', figures_to_check: true } }],
});
const CARDS = [MEETING, MAIL, INTEREST, WEATHER, NEWS];

function found(query: string): string[] {
  const keys = foundKeys(searchIndex(CARDS, ctx()), query);
  return keys === null
    ? ['(no search)']
    : CARDS.filter(c => keys.has(feedCardKey(c))).map(c => c.item_key);
}

describe('foundKeys', () => {
  it('finds a title whatever its case and accents', () => {
    expect(found('reunion budgetaire')).toEqual(['m-1']);
  });

  it('finds what a card’s facts and badges say, in the page’s language', () => {
    expect(found('emile zola')).toEqual(['ma:1']);
    // The « Répondu » badge of an answered mail is a word the card shows.
    expect(found('répondu')).toEqual(['ma:1']);
    // So is the reserve under the words of a News article.
    expect(found('chiffre à vérifier')).toEqual(['n-1']);
  });

  it('finds the excerpt and the names of the sources a card cites', () => {
    expect(found('lignes européennes')).toEqual(['i-1']);
    expect(found('monde diplomatique')).toEqual(['i-1']);
  });

  it('finds a card by its kind’s name', () => {
    expect(found('météo')).toEqual(['w-1']);
  });

  it('keeps the words in the order typed, as every search of the application does', () => {
    expect(found('zola emile')).toEqual([]);
  });

  it('searches nothing for an empty or blank query', () => {
    expect(found('')).toEqual(['(no search)']);
    expect(found('   ')).toEqual(['(no search)']);
  });

  it('never matches the address of a source, only its name', () => {
    expect(found('example.org')).toEqual([]);
  });
});

describe('searchIndex', () => {
  it('folds the server’s largest answer within a keystroke’s budget, once per feed', () => {
    const many = Array.from({ length: 500 }, (_, index) =>
      card('news', `n-${index}`, {
        title: `Article ${index}`,
        excerpt: 'Un texte de taille réelle.',
      })
    );
    const started = performance.now();
    const index = searchIndex(many, ctx());
    // A keystroke's budget, with room for a loaded runner: what it guards is a cost per card
    // that grows (a formatter built per call, a pass over every card per card).
    expect(performance.now() - started).toBeLessThan(250);
    expect(index.size).toBe(500);
    expect(foundKeys(index, 'article 499')).toEqual(new Set([feedCardKey(many[499])]));
  });
});
