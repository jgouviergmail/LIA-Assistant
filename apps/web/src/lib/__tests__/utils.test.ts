/**
 * Unit tests for the shared low-level utilities: Tailwind class merging,
 * Google-image proxy rewriting (COEP compatibility), UUID generation (secure
 * and insecure-context fallback), and accent-insensitive search normalization.
 */
import { describe, expect, it, vi } from 'vitest';

import {
  cn,
  findNormalizedMatches,
  findWordMatches,
  foldedSearchWords,
  generateUUID,
  normalizeSearchText,
  proxyGoogleImageUrl,
  searchWords,
} from '../utils';
import searchWordCases from './search-words.cases.json';

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

describe('cn', () => {
  it('joins truthy classes and drops falsy ones', () => {
    expect(cn('a', false && 'b', undefined, 'c')).toBe('a c');
  });

  it('resolves conflicting Tailwind utilities (last wins)', () => {
    expect(cn('p-2', 'p-4')).toBe('p-4');
    expect(cn('text-red-500', 'text-blue-500')).toBe('text-blue-500');
  });

  it('reads text-px-N as a font size, never as a text colour', () => {
    // Read as a colour, the caption size silently dropped the colour beside it
    // (the cyan skill badge lost `text-cyan-800`).
    expect(cn('text-px-10', 'text-cyan-800')).toBe('text-px-10 text-cyan-800');
    expect(cn('text-px-10', 'text-px-9')).toBe('text-px-9');
    expect(cn('text-sm', 'text-px-11')).toBe('text-px-11');
    expect(cn('text-px-11', 'text-xs')).toBe('text-xs');
  });

  it('keeps the ground under a gradient written by its former name', () => {
    // Read as a colour, `bg-gradient-to-*` merged the ground away: the help page's contact
    // card and the weather page's banner showed the page behind their wash.
    expect(cn('bg-card', 'bg-gradient-to-br from-primary/5')).toBe(
      'bg-card bg-gradient-to-br from-primary/5'
    );
    expect(cn('bg-gradient-to-r', 'bg-gradient-to-br')).toBe('bg-gradient-to-br');
    expect(cn('bg-gradient-to-r', 'bg-linear-to-br')).toBe('bg-linear-to-br');
    expect(cn('bg-gradient-to-r', 'bg-none')).toBe('bg-none');
  });
});

describe('proxyGoogleImageUrl', () => {
  it('rewrites Google user-content hosts through the auth proxy', () => {
    const url = 'https://lh3.googleusercontent.com/a/photo=s96';
    expect(proxyGoogleImageUrl(url)).toBe(
      `/api/v1/auth/profile-image-proxy?url=${encodeURIComponent(url)}`
    );
  });

  it('leaves non-Google URLs untouched', () => {
    expect(proxyGoogleImageUrl('https://example.com/pic.png')).toBe('https://example.com/pic.png');
  });

  it('returns null for a null/undefined input', () => {
    expect(proxyGoogleImageUrl(null)).toBeNull();
    expect(proxyGoogleImageUrl(undefined)).toBeNull();
  });

  it('returns an unparseable URL unchanged (catch branch)', () => {
    expect(proxyGoogleImageUrl('not a url')).toBe('not a url');
  });
});

describe('generateUUID', () => {
  it('uses crypto.randomUUID in a secure context', () => {
    const spy = vi
      .spyOn(crypto, 'randomUUID')
      .mockReturnValue('11111111-1111-4111-8111-111111111111');
    expect(generateUUID()).toBe('11111111-1111-4111-8111-111111111111');
    spy.mockRestore();
  });

  it('falls back to getRandomValues when randomUUID is unavailable', () => {
    const cryptoObj = crypto as unknown as { randomUUID?: () => string };
    const saved = cryptoObj.randomUUID;
    cryptoObj.randomUUID = undefined;
    try {
      const id = generateUUID();
      expect(id).toMatch(UUID_RE);
    } finally {
      cryptoObj.randomUUID = saved;
    }
  });
});

describe('normalizeSearchText', () => {
  it('lowercases and strips diacritics', () => {
    expect(normalizeSearchText('Café')).toBe('cafe');
    expect(normalizeSearchText('Gérard')).toBe('gerard');
    expect(normalizeSearchText('Ñoño')).toBe('nono');
    expect(normalizeSearchText('DÉJÀ')).toBe('deja');
  });

  it('folds the curly apostrophe onto the one a keyboard produces', () => {
    // Measured defect: "application d’authentification" (U+2019) could not be
    // found by typing "d'authentification", which is what every keyboard emits.
    expect(normalizeSearchText('d’authentification')).toBe("d'authentification");
    expect(normalizeSearchText('L‘Assistant')).toBe("l'assistant");
    expect(normalizeSearchText('lʼapp')).toBe("l'app");
    // Both directions: a query typed with the curly form must reach ASCII text.
    expect(normalizeSearchText("aujourd'hui")).toBe(normalizeSearchText('aujourd’hui'));
  });

  it('folds no-break spaces onto a plain space', () => {
    // French typography puts U+00A0 / U+202F before double punctuation; a
    // multi-word query is typed with plain spaces.
    expect(normalizeSearchText('Voix : activée')).toBe('voix : activee');
    expect(normalizeSearchText('50 %')).toBe('50 %');
  });

  it('never changes the character count', () => {
    // Load-bearing invariant, not a style preference: `findNormalizedMatches`
    // maps normalized offsets back to original ones by summing
    // `normalizeSearchText(char).length`. A folding that expanded (ß → ss) or
    // dropped a character would silently shift every highlight built on it.
    const samples = [
      'd’authentification',
      'Voix : activée',
      '50 %',
      'Café ‘quoted’ text',
      'Größe / cœur / æther',
      '简体中文の設定',
    ];
    for (const sample of samples) {
      // Diacritics are the one deliberate exception: a combining mark is
      // REMOVED, so only precomposed input keeps its length. Compare against
      // the accent-stripped baseline rather than the raw sample.
      const baseline = sample.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
      expect(normalizeSearchText(sample), `folding resized ${JSON.stringify(sample)}`).toHaveLength(
        baseline.length
      );
    }
  });

  it('keeps findNormalizedMatches aligned on folded text', () => {
    // The end-to-end proof of the invariant above: a query typed with the ASCII
    // apostrophe must select the ORIGINAL curly characters, at the right offsets.
    const text = 'Passkeys, application d’authentification et mot de passe.';
    const ranges = findNormalizedMatches(text, normalizeSearchText("d'authentification"));
    expect(ranges).toHaveLength(1);
    expect(text.slice(ranges[0].start, ranges[0].end)).toBe('d’authentification');
  });

  it('maps every match where a scan of the whole text would (bisection, same ranges)', () => {
    /** The mapping as it was first written, one scan of the text per bound: the reference. */
    const scanned = (text: string, query: string) => {
      const normalized = normalizeSearchText(text);
      const map: number[] = [];
      let position = 0;
      for (let i = 0; i < text.length; i++) {
        map.push(position);
        position += normalizeSearchText(text[i]).length;
      }
      map.push(position);
      const startOf = (ns: number) => {
        for (let i = 0; i < text.length; i++) if (map[i + 1] > ns) return i;
        return text.length;
      };
      const endOf = (ne: number) => {
        for (let i = 0; i < text.length; i++) if (map[i] >= ne) return i;
        return text.length;
      };
      const ranges: Array<{ start: number; end: number }> = [];
      for (let from = 0; query;) {
        const ns = normalized.indexOf(query, from);
        if (ns === -1) break;
        ranges.push({ start: startOf(ns), end: endOf(ns + query.length) });
        from = ns + query.length;
      }
      return ranges;
    };
    const texts = [
      'Réunion, RÉUNION et reunion : trois fois réunion.',
      // Accents written as a letter then a combining mark: the mark maps to nothing.
      'été d’été, puis l’été',
      'aaaaa',
      'Größe / cœur / æther, encore cœur',
      `${'x'.repeat(40)}fin`,
      'fin',
      '',
    ];
    const queries = ['reunion', 'ete', 'aa', 'a', 'fin', 'coeur', 'x', 'é', 'r', 'absent'];
    let matches = 0;
    for (const text of texts) {
      for (const query of queries) {
        const normalizedQuery = normalizeSearchText(query);
        const found = findNormalizedMatches(text, normalizedQuery);
        expect(found, `${JSON.stringify(text)} / ${query}`).toEqual(scanned(text, normalizedQuery));
        matches += found.length;
      }
    }
    // The corpus exercises the mapping, not only its absence.
    expect(matches).toBeGreaterThan(50);
  });
});

describe('searchWords', () => {
  it('cuts a search into the words the server reads', () => {
    // ONE table of cases, read by this splitter and by the server's
    // (`apps/api/src/core/sql_search.py`): what the server finds is what the page marks.
    const { cases } = searchWordCases;
    expect(cases.length).toBeGreaterThan(20);

    const read = Object.fromEntries(cases.map(({ search }) => [search, searchWords(search)]));

    expect(read).toEqual(Object.fromEntries(cases.map(({ search, words }) => [search, words])));
  });

  it('folds the words once for a caller that reads many texts', () => {
    expect(foldedSearchWords('Dévis devis, « TOITURE »')).toEqual(['devis', 'toiture']);
    expect(foldedSearchWords('   ')).toEqual([]);
  });
});

describe('findWordMatches', () => {
  const marked = (text: string, query: string): string[] =>
    findWordMatches(text, foldedSearchWords(query)).map(({ start, end }) => text.slice(start, end));

  it('marks every word of a search on the original characters, in the order of the text', () => {
    expect(marked('La RÉUNION de lundi : apporter le devis', 'devis, reunion')).toEqual([
      'RÉUNION',
      'devis',
    ]);
  });

  it('marks every occurrence of every word', () => {
    expect(marked('devis, toiture, puis devis', 'toiture devis')).toEqual([
      'devis',
      'toiture',
      'devis',
    ]);
  });

  it('gives one mark where two words overlap or touch', () => {
    expect(marked('un rendez-vous', 'rendez rendez-vous vous')).toEqual(['rendez-vous']);
    expect(marked('abcd', 'ab cd')).toEqual(['abcd']);
  });

  it('marks nothing for a blank search or a word the text does not hold', () => {
    expect(marked('le devis', '  ')).toEqual([]);
    expect(marked('le devis', 'toiture')).toEqual([]);
  });
});
