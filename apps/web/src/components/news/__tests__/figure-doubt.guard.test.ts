/**
 * No module of the page holds an article's words without saying what it does of a figure in
 * doubt.
 *
 * A title whose figure its translation could not vouch for is published with that doubt
 * (ADR-402 (t)), and the API names it on every shape that carries the words. The one way left
 * to mislead is a screen that takes the words and drops the doubt; found one screen at a time,
 * the next one forgets again. So the family is every module typing one of those shapes, read
 * from what it IMPORTS (never from the name of a variable), and each draws the sign — read from
 * the elements it renders — or declares here why nobody reads these words through it.
 * `apps/api/tests/unit/domains/news/test_figure_doubt_is_said_guard.py` holds the API's own.
 */
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const SRC = path.resolve(__dirname, '../../..');
/** The shapes that carry an article's title, its lead, its blocks or a quotation of them. */
const WORDS = new Set([
  'NewsItem',
  'NewsPageData',
  'NewsArticleView',
  'NewsLocaleView',
  'NewsEvidenceArticle',
  'NewsAssistView',
  'NewsFeedAssist',
  'NewsAIQuote',
  'NewsFactClaim',
  'NewsFactSignal',
  'NewsData',
]);
const HOMES = new Set(['@/types/news', '@/types/briefing']);
/** What says the doubt: the sign, the marks of a card that hold it, a block's own note. */
const SIGNS = new Set(['NewsFigureSign', 'QuotedFigureSign', 'ArticleMarks', 'NewsBlockNotes']);

/** They take the words and draw no sign: why nothing is lost there. */
const SILENT: Readonly<Record<string, string>> = {
  'components/news/NewsAssistOutcome.tsx': 'hands an answer on to the component drawing its kind',
  'components/news/NewsFeed.tsx': 'lays the cards out, NewsArticleCard draws their words',
  'components/news/NewsMagazine.tsx': 'composes the sheet, NewsMagazineStory draws each story',
  'components/news/NewsPageSelection.tsx': 'reads the page and turns it, NewsFeed draws it',
  'components/news/NewsPointRequest.tsx': 'counts the articles a point reads, shows no word',
  'hooks/useNewsArticle.ts': 'reads the article from the API and hands it on whole',
  'hooks/useNewsAssist.ts': 'reads an answer from the API and hands it on whole',
  'hooks/useNewsFeed.ts': 'reads the page from the API and hands it on whole',
  'lib/news/assist.ts': 'sorts the points of an answer, finds the article each one quotes',
  'lib/news/fact-check.ts': 'finds a reference source and its gaps, reads no article word',
  'lib/news/feed-settle.ts': 'puts a fresh row at the place of the one on screen, whole',
  'lib/news/magazine.ts': 'places the articles on the sheet by their order alone',
  'lib/news/translation-counts.ts': 'subtracts two counts of the page',
  'types/briefing.ts': 'names the shape the home is answered',
};

function parsed(name: string, source: string): ts.SourceFile {
  return ts.createSourceFile(name, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
}

/** Whether a module types one of the shapes that carry an article's words. */
function holds(file: ts.SourceFile): boolean {
  return file.statements.some(statement => {
    if (!ts.isImportDeclaration(statement)) return false;
    if (!ts.isStringLiteral(statement.moduleSpecifier)) return false;
    if (!HOMES.has(statement.moduleSpecifier.text)) return false;
    const named = statement.importClause?.namedBindings;
    // The whole namespace: every shape is within reach.
    if (named && ts.isNamespaceImport(named)) return true;
    return Boolean(
      named?.elements.some(element => WORDS.has((element.propertyName ?? element.name).text))
    );
  });
}

/** Whether a module draws the sign: an element it renders, never a mention. */
function tells(file: ts.SourceFile): boolean {
  let found = false;
  const visit = (node: ts.Node): void => {
    if (
      (ts.isJsxSelfClosingElement(node) || ts.isJsxOpeningElement(node)) &&
      SIGNS.has(node.tagName.getText(file))
    ) {
      found = true;
    }
    if (!found) ts.forEachChild(node, visit);
  };
  visit(file);
  return found;
}

/** Every module of the application, its tests aside. */
function modules(folder = ''): string[] {
  return readdirSync(path.join(SRC, folder), { withFileTypes: true }).flatMap(entry => {
    const relative = folder ? `${folder}/${entry.name}` : entry.name;
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : modules(relative);
    return /\.tsx?$/.test(entry.name) ? [relative] : [];
  });
}

const HOLDERS = new Map(
  modules().flatMap(relative => {
    const source = readFileSync(path.join(SRC, relative), 'utf8');
    if (![...HOMES].some(home => source.includes(home))) return [];
    const file = parsed(relative, source);
    return holds(file) ? [[relative, tells(file)] as const] : [];
  })
);

describe('the figure in doubt of a News article', () => {
  it('is said by every module that holds the words, or declared why not', () => {
    const undeclared = [...HOLDERS]
      .filter(([relative, told]) => !told && !(relative in SILENT))
      .map(([relative]) => relative);
    expect(
      undeclared,
      'modules holding a News article’s words and saying nothing of a figure in doubt: draw ' +
        '`NewsFigureSign` beside the words, or declare here why nobody reads them there'
    ).toEqual([]);
  });

  it('has no declaration outliving what it declares', () => {
    const stale = Object.keys(SILENT).filter(relative => HOLDERS.get(relative) !== false);
    expect(stale).toEqual([]);
    for (const reason of Object.values(SILENT)) {
      expect(reason.split(' ').length).toBeGreaterThanOrEqual(5);
    }
  });

  it.each([
    [
      'a card drawing the title alone',
      "import type { NewsItem } from '@/types/news';\n" +
        'export const Card = ({ item }: { item: NewsItem }) => <p>{item.title}</p>;',
    ],
    [
      'a shape under another name',
      "import type { NewsPageData as Feed } from '@/types/news';\n" +
        'export const Row = ({ page }: { page: Feed }) => <p>{page.items[0]?.title}</p>;',
    ],
    [
      'a sign named in a comment and in a string, never drawn',
      "import type * as News from '@/types/news';\n" +
        "// <NewsFigureSign />\nexport const Row = (_: News.NewsItem) => <p>{'<ArticleMarks>'}</p>;",
    ],
  ])('sees %s', (_case, source) => {
    // A guard that runs for no failing case guards nothing.
    const file = parsed('case.tsx', source);
    expect(holds(file)).toBe(true);
    expect(tells(file)).toBe(false);
  });

  it('leaves alone a module that takes no article’s words', () => {
    const source =
      "import type { NewsSource } from '@/types/news';\nexport type Kept = NewsSource;";
    expect(holds(parsed('case.tsx', source))).toBe(false);
  });
});
