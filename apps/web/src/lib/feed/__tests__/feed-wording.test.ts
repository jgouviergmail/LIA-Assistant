/**
 * What a card of the feed says, in the application's language and on the person's wall
 * (ADR-422): the real locales, so the words under test are the words the page shows.
 */
import { createInstance, type TFunction } from 'i18next';
import { beforeAll, describe, expect, it } from 'vitest';

import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import type { Language } from '@/i18n/settings';
import { groupByAddedDay } from '@/lib/feed/days';
import { cardBadges, cardFacts, cardReserve, cardTitle } from '@/lib/feed/facts';
import type { FeedCard } from '@/lib/feed/schemas';
import { dayWord, type WhenContext } from '@/lib/feed/when';

const translations: Record<string, TFunction> = {};

beforeAll(async () => {
  for (const [language, resource] of [
    ['fr', fr],
    ['en', en],
  ] as const) {
    const instance = createInstance();
    await instance.init({
      lng: language,
      resources: { [language]: { translation: resource } },
      interpolation: { escapeValue: false },
    });
    translations[language] = instance.t;
  }
});

/** 08:00 in Paris on Monday 14 December 2026. */
const NOW = new Date('2026-12-14T07:00:00Z');

function ctx(language: Language = 'fr', zone = 'Europe/Paris', now = NOW): WhenContext {
  return { t: translations[language], language, zone, now };
}

function card(
  kind: FeedCard['kind'],
  labelKey: string,
  values: FeedCard['facts'][0]['values'],
  title = ''
): FeedCard {
  return {
    kind,
    item_key: 'k-1',
    variant: null,
    occurred_at: null,
    title,
    excerpt: null,
    facts: [{ label_key: labelKey, values }],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: '2026-12-14T07:30:00Z',
  };
}

describe('the days of the feed', () => {
  it('says today, tomorrow and yesterday on the person’s wall, else the date', () => {
    expect(dayWord('2026-12-14', ctx())).toBe("aujourd'hui");
    expect(dayWord('2026-12-15', ctx())).toBe('demain');
    expect(dayWord('2026-12-13', ctx())).toBe('hier');
    // 11:30 UTC on the 14th: 12:30 that day in Paris, already 00:30 on the 15th in Auckland.
    expect(dayWord('2026-12-14T11:30:00Z', ctx('fr', 'Europe/Paris'))).toBe("aujourd'hui");
    expect(dayWord('2026-12-14T11:30:00Z', ctx('fr', 'Pacific/Auckland'))).toBe('demain');
    expect(dayWord('2026-12-17', ctx())).toMatch(/17/);
  });

  it('groups the cards under the day each was added on, in the person’s zone', () => {
    // 21:00 and 10:00 on the 14th in Paris; 09:00 on the 15th and 22:00 on the 14th in Auckland.
    const late = { ...card('news', 'news', {}), added_at: '2026-12-14T20:00:00Z' };
    const early = { ...card('news', 'news', {}), added_at: '2026-12-14T09:00:00Z' };

    const paris = groupByAddedDay([late, early], 'Europe/Paris', 'fr');
    const auckland = groupByAddedDay([late, early], 'Pacific/Auckland', 'fr');

    expect(paris.map(day => day.cards.length)).toEqual([2]);
    expect(auckland.map(day => day.key)).toEqual(['2026-12-15', '2026-12-14']);
  });
});

describe('what a card says', () => {
  it('words a pressing mail: who, how pressing, by when, an answer awaited', () => {
    const mail = card('email', 'mail', {
      sender: 'Claire',
      priority: 'urgent',
      deadline: '2026-12-15',
      reply_expected: true,
    });

    expect(cardFacts(mail, ctx())).toEqual([
      'Claire',
      'Urgent',
      'échéance demain',
      'Réponse attendue',
    ]);
    expect(cardFacts(mail, ctx('en'))).toEqual([
      'Claire',
      'Urgent',
      'due tomorrow',
      'Reply expected',
    ]);
  });

  it('says of a News article that its words hold a figure to check, in the News’ own words', () => {
    const doubtful = card('news', 'news', { source: 'Public Science', figures_to_check: true });

    expect(cardReserve(doubtful, ctx())).toBe('Chiffre à vérifier');
    expect(cardReserve(doubtful, ctx('en'))).toBe('Figure to check');
    // It speaks of the card's words: neither a fact of the article nor a state of the item.
    expect(cardFacts(doubtful, ctx())).toEqual(['Public Science']);
    expect(cardBadges(doubtful, ctx())).toEqual([]);
  });

  it('says nothing of an article whose figures were all found, nor of another kind', () => {
    expect(cardReserve(card('news', 'news', { source: 'Public Science' }), ctx())).toBeNull();
    expect(cardReserve(card('news', 'news', { figures_to_check: false }), ctx())).toBeNull();
    // The flag is the News' own: the same key on another kind says nothing.
    expect(cardReserve(card('email', 'mail', { figures_to_check: true }), ctx())).toBeNull();
  });

  it('words a ticket in the board’s own words, its column and who moved it', () => {
    const moved = card('workboard', 'workboard_event', {
      event: 'status_changed',
      actor: 'peer',
      actor_name: 'Camille',
      from: 'in_progress',
      to: 'done',
    });
    const handedBack = card('workboard', 'workboard_event', {
      event: 'assigned',
      actor: 'lia',
      actor_name: null,
      reason: 'handed_back',
      from_user: false,
      to_user: false,
    });

    expect(cardFacts(moved, ctx('en'))).toEqual(['Camille', 'Column changed → Done']);
    expect(cardFacts(handedBack, ctx('en'))).toEqual(['LIA', 'LIA hands the ticket back to you']);
  });

  it('names a day of health from its facts and compares its steps with the previous days', () => {
    const day = card('health', 'health_day', {
      date: '2026-12-13',
      steps: 8432,
      heart_rate: 68.4,
      steps_vs_previous_pct: -12,
    });

    expect(cardTitle(day, ctx())).toBe('Ta journée — hier');
    expect(cardFacts(day, ctx('en'))).toEqual([
      '8,432 steps',
      '12% below the previous days',
      'average heart rate 68',
    ]);
  });

  it('leaves out what a wording cannot read, and names an untitled card by its kind', () => {
    const odd = card('task', 'task', { due: 42, list: '' });

    expect(cardFacts(odd, ctx())).toEqual([]);
    expect(cardTitle(odd, ctx())).toBe('Tâches');
    expect(cardFacts(card('task', 'unknown_key', { a: 'b' }), ctx())).toEqual([]);
  });

  it('says when a mail arrived, and a film’s votes, genres and original title', () => {
    const mail = card('email', 'mail', { sender: 'Ana', received_at: '2026-12-14T07:40:00Z' });
    const film = card('cinema', 'cinema', {
      released_on: '2026-12-16',
      rating: 7.4,
      votes: 1234,
      genres: ['Drame', 'Thriller', 'Documentaire'],
      original_title: 'The Journey',
    });

    expect(cardFacts(mail, ctx())).toEqual(['Ana', "Reçu aujourd'hui · 08:40"]);
    expect(cardFacts(film, ctx())).toEqual([
      'Sortie mer. 16 déc.',
      '★ 7,4',
      '1 234 votes',
      'Drame, Thriller et Documentaire',
      'Titre original\u00a0: The Journey',
    ]);
  });

  it('leaves out a member of a vocabulary this page does not know, never its key', () => {
    const mail = card('email', 'mail', { sender: 'Ana', priority: 'someday' });
    const warning = card('weather', 'weather_warning', { severity: 'APOCALYPTIC' });
    const work = card('stream', 'stream', { kind: 'podcast' });

    expect(cardFacts(mail, ctx())).toEqual(['Ana']);
    expect(cardFacts(warning, ctx())).toEqual([]);
    expect(cardFacts(work, ctx())).toEqual([]);
  });

  it('words an appointment of the whole day, and one with its hours', () => {
    const allDay = card('event', 'event', {
      start: '2026-12-15T00:00:00+01:00',
      end: null,
      all_day: true,
    });
    const timed = card('event', 'event', {
      start: '2026-12-14T09:00:00Z',
      end: '2026-12-14T10:30:00Z',
      all_day: false,
    });

    expect(cardFacts(allDay, ctx())).toEqual(['demain · toute la journée']);
    expect(cardFacts(timed, ctx())).toEqual(["aujourd'hui · 10:00–11:30"]);
  });
});
