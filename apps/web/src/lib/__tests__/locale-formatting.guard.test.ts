/**
 * A number or a date shown to the reader is written in the APP's language.
 *
 * `toLocaleString()`, `toLocaleDateString()` and `toLocaleTimeString()` called
 * without a locale read the BROWSER's language, which is not the person's
 * whenever the two differ: measured 2026-11-19 on a French page, a knowledge
 * space's document read « 10/1/2026 » and « 1,000 tokens (0.000100 €) ». The
 * doors are `formatDate`, `formatNumber`, `formatCompactNumber`,
 * `formatEuro` and `formatFileSize` (`lib/format`), the language through
 * `languageOf(i18n.language)`. Fourteen calls were rewritten; none may return.
 */
import { describe, expect, it } from 'vitest';

import { isCommentLine, readSources } from '@/__tests__/source-scan';

/** A locale formatter called with nothing between its parentheses. */
const BROWSER_LOCALE = /\.toLocale(?:Date|Time)?String\(\s*\)/;

const SOURCES = readSources(file => !file.isTest && /\.(ts|tsx)$/.test(file.relative));

/** Every line, outside prose, that formats in the browser's language. */
function browserLocaleLines(files: readonly { relative: string; text: string }[]): string[] {
  return files.flatMap(file =>
    file.text
      .split('\n')
      .map((line, index) => ({ line, at: `${file.relative}:${index + 1}` }))
      .filter(({ line }) => !isCommentLine(line) && BROWSER_LOCALE.test(line))
      .map(({ at, line }) => `${at}  ${line.trim()}`)
  );
}

describe('a value shown to the reader is formatted in the app language', () => {
  it('finds a formatter that reads the browser language (the guard sees what it guards)', () => {
    const fixture = [
      {
        relative: 'x.tsx',
        text: 'const a = n.toLocaleString();\nconst b = d.toLocaleDateString( );',
      },
      { relative: 'y.tsx', text: "const c = n.toLocaleString('fr-FR');\n// a.toLocaleString()" },
    ];
    expect(browserLocaleLines(fixture)).toEqual([
      'x.tsx:1  const a = n.toLocaleString();',
      'x.tsx:2  const b = d.toLocaleDateString( );',
    ]);
  });

  it('reads the tree: an empty walk would guard nothing', () => {
    expect(SOURCES.length).toBeGreaterThan(1500);
  });

  it('has no formatter that reads the browser language', () => {
    expect(
      browserLocaleLines(SOURCES),
      'Format through lib/format (formatDate, formatNumber, formatCompactNumber, formatEuro, ' +
        'formatFileSize) with languageOf(i18n.language), never the browser locale.'
    ).toEqual([]);
  });
});
