/** What an answer's layouts read: a point's pages, an explanation's parts, a text's sentences. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { explanationParts, openableUrl, quotedPages, sentencesOf } from '@/lib/news/assist';
import type { NewsAIPoint, NewsWebContext, NewsWebSource } from '@/types/news';

const page = (id: number): NewsWebSource => ({
  id,
  url: `https://site${id}.example/page`,
  site: `site${id}.example`,
  title: `Page ${id}`,
  blocks: [],
});
const web = (...ids: number[]): NewsWebContext => ({
  status: ids.length > 0 ? 'used' : 'empty',
  provider: 'searxng',
  query: 'Un titre',
  searched_at: '2026-12-01T10:00:00Z',
  sources: ids.map(page),
});
const quote = (article: number) => ({ article, block: 'b', quote: 'q' });
const point = (kind: NewsAIPoint['kind'], text = kind): NewsAIPoint => ({ kind, text, quotes: [] });

describe('the public pages a point quotes', () => {
  it('names each once, in the order cited, and never an article', () => {
    // 1 is the article: it is no page of the search.
    const cited = quotedPages([quote(3), quote(1), quote(2), quote(3)], web(2, 3));
    expect(cited.map(found => found.id)).toEqual([3, 2]);
  });
  it.each([null, undefined, web()])('names none where no page was read (%#)', context => {
    expect(quotedPages([quote(2)], context)).toEqual([]);
  });
});

describe('a page’s address', () => {
  it('is opened when it is a plain web address', () => {
    expect(openableUrl('https://site.example/a?b=c')).toBe('https://site.example/a?b=c');
    expect(openableUrl('http://site.example/')).toBe('http://site.example/');
  });
  it.each([
    'javascript:alert(1)',
    'data:text/html,<script>alert(1)</script>',
    'ftp://site.example/file',
    'https://user:secret@site.example/a',
    '/relative/path',
    'not an address',
    '',
  ])('is never a link when a browser should not open it: %s', address => {
    expect(openableUrl(address)).toBeNull();
  });
});

describe('an explanation’s three parts', () => {
  it('sorts the points under the subject’s context, what the article says, and where it may lead', () => {
    const parts = explanationParts([
      point('outlook'),
      point('reported'),
      point('context'),
      point('explanation'),
    ]);
    expect(parts.map(group => [group.part, group.points.map(entry => entry.kind)])).toEqual([
      ['context', ['context']],
      ['article', ['reported', 'explanation']],
      ['outlook', ['outlook']],
    ]);
  });
  it('puts what the model knows with the context, and what it foresees with the outlook', () => {
    const parts = explanationParts(
      [point('reported')],
      [
        { kind: 'scenario', text: 'Une baisse au printemps.' },
        { kind: 'knowledge', text: 'Un taux directeur est un prix.' },
        { kind: 'scenario', text: 'Ou un statu quo prolongé.' },
      ]
    );
    expect(
      parts.map(group => [group.part, group.points.length, group.insights.map(entry => entry.text)])
    ).toEqual([
      // A part the model alone writes still stands: its own words are not dropped.
      ['context', 0, ['Un taux directeur est un prix.']],
      ['article', 1, []],
      ['outlook', 0, ['Une baisse au printemps.', 'Ou un statu quo prolongé.']],
    ]);
  });
  it('holds only the parts that have a point, and drops none by its label', () => {
    const parts = explanationParts([point('reported'), point('agreement')]);
    expect(parts).toHaveLength(1);
    expect(parts[0]?.part).toBe('article');
    expect(parts[0]?.points).toHaveLength(2);
  });
});

describe('a text’s sentences', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('gives each sentence its own piece', () => {
    expect(
      sentencesOf('Le sommet s’ouvre lundi. Les marchés reculent ! Qui gagne ?', 'fr')
    ).toEqual(['Le sommet s’ouvre lundi.', 'Les marchés reculent !', 'Qui gagne ?']);
    expect(sentencesOf('峰会周一开幕。市场下跌。', 'zh')).toEqual(['峰会周一开幕。', '市场下跌。']);
  });

  it.each([
    ['fr', 'M. Durand présidera le sommet. Il s’ouvre lundi.', 2],
    ['en', 'The U.S. Senate voted on Tuesday. Dr. Smith abstained.', 2],
    ['de', 'Der Gipfel beginnt am 3. Juli in Berlin. Er dauert zwei Tage.', 2],
    ['fr', 'La hausse atteint 2,5 % en 2026. Elle était de 1,8 % en 2025.', 2],
  ])('never opens a line after an abbreviation or an ordinal (%s)', (language, text, count) => {
    const sentences = sentencesOf(text, language);
    expect(sentences).toHaveLength(count);
    // Nothing is lost or reordered: the pieces are the text.
    expect(sentences.join(' ')).toBe(text);
    // No piece is a stranded title, initial or number.
    expect(sentences.every(sentence => sentence.split(/\s+/).length >= 3)).toBe(true);
  });

  it('keeps one sentence whole, and an empty text empty', () => {
    expect(sentencesOf('  Une seule phrase, sans point final  ', 'fr')).toEqual([
      'Une seule phrase, sans point final',
    ]);
    expect(sentencesOf('   ', 'fr')).toEqual([]);
  });

  it('keeps the text in one piece where the browser cannot segment', () => {
    vi.stubGlobal('Intl', { ...Intl, Segmenter: undefined });
    expect(sentencesOf('Une phrase. Une autre.', 'fr')).toEqual(['Une phrase. Une autre.']);
  });
});
