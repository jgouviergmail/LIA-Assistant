/**
 * The Language Quarter's catalogue identities and the Italian quarter, as literals that
 * import nothing at run time: the public capture campaign reads them as data, where the
 * journeys' module (`language-data.ts`, which reads the server's cast file and the World's
 * venues) cannot be loaded.
 */
import type { LanguageCatalog, QuarterView } from '../../src/types/language';

/** Three venues of the real catalogue, with their real situations and levels. */
export const LANGUAGE_CATALOG: LanguageCatalog = {
  languages: ['fr', 'en', 'es', 'de', 'it', 'zh-CN'],
  levels: ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'],
  variants: {
    fr: ['fr-FR', 'fr-CA'],
    en: ['en-GB', 'en-US'],
    es: ['es-ES', 'es-MX'],
    de: ['de-DE'],
    it: ['it-IT'],
    'zh-CN': ['zh-CN'],
  },
  venues: [
    {
      id: 'station',
      culture: 'civic',
      situations: [
        { id: 'buy_ticket', theme: 'transport', level: 'A1' },
        { id: 'change_ticket', theme: 'transport', level: 'A2' },
        { id: 'missed_connection', theme: 'transport', level: 'B1' },
      ],
    },
    {
      id: 'cafe',
      culture: 'italian',
      situations: [
        { id: 'order_coffee', theme: 'food', level: 'A1' },
        { id: 'catch_up_friend', theme: 'social', level: 'A2' },
      ],
    },
    {
      id: 'trattoria',
      culture: 'italian',
      situations: [
        { id: 'book_table', theme: 'food', level: 'A2' },
        { id: 'restaurant_complaint', theme: 'food', level: 'B1' },
      ],
    },
  ],
  residents: ['painter', 'retiree'],
};

/** The quarter as it speaks Italian, as `catalog.quarter_view('it')` writes it. */
export const ITALIAN_QUARTER: QuarterView = {
  language: 'it',
  venues: [
    {
      id: 'station',
      sign: 'Stazione',
      keeper: {
        id: 'keeper.station',
        name: 'Luca',
        greeting: 'Buongiorno! Dove desidera andare oggi?',
      },
    },
    {
      id: 'cafe',
      sign: 'Caffè',
      keeper: { id: 'keeper.cafe', name: 'Giulia', greeting: 'Buongiorno! Cosa le preparo?' },
    },
    {
      id: 'trattoria',
      sign: 'Trattoria',
      keeper: {
        id: 'keeper.trattoria',
        name: 'Franco',
        greeting: 'Buonasera! Un tavolo per quante persone?',
      },
    },
  ],
  residents: [
    {
      id: 'resident.painter',
      name: 'Lorenzo',
      greeting: 'Oh, ciao! Occhio alla vernice… Che te ne pare finora?',
      role: 'painter',
    },
    {
      id: 'resident.retiree',
      name: 'Pina',
      greeting: 'Buongiorno! Oggi i piccioni hanno fame. Che bella giornata, vero?',
      role: 'retiree',
    },
  ],
};
