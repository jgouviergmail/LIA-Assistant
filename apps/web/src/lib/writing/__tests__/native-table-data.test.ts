import { expect, it } from 'vitest';
import { holdsFigure, tableRows, type TableBounds } from '../native-table-data';

function paragraph(...texts: string[]) {
  return {
    kind: 'paragraph',
    paragraph: {
      props: { text: 'never read: formatting says nothing' },
      inlines: texts.map(text => ({ kind: 'run', run: { text } })),
    },
  };
}

function cell(text: string, spans: { colSpan?: number; rowSpan?: number } = {}) {
  return { ...spans, content: text ? [paragraph(text)] : [] };
}

function table(...rows: ReturnType<typeof cell>[][]) {
  return { kind: 'table', table: { rows: rows.map(cells => ({ cells })) } };
}

function bounds(startRow: number, startColumn: number, endRow: number, endColumn: number) {
  return {
    start: { rowIndex: startRow, columnIndex: startColumn },
    end: { rowIndex: endRow, columnIndex: endColumn },
  } satisfies TableBounds;
}

const SALES = table(
  [cell('Mois'), cell('Ventes'), cell('Marge')],
  [cell('Janvier'), cell('1 250,50 €'), cell('12 %')],
  [cell('Février'), cell('980 €'), cell('9,5 %')]
);

it('reads the selected cells row by row, every cell kept apart', () => {
  expect(tableRows(SALES, bounds(0, 0, 2, 2))).toEqual([
    ['Mois', 'Ventes', 'Marge'],
    ['Janvier', '1 250,50 €', '12 %'],
    ['Février', '980 €', '9,5 %'],
  ]);
});

it('keeps only the cells inside the selection', () => {
  expect(tableRows(SALES, bounds(1, 0, 2, 1))).toEqual([
    ['Janvier', '1 250,50 €'],
    ['Février', '980 €'],
  ]);
});

it('joins the runs of a paragraph and the paragraphs of a cell', () => {
  const twoBlocks = {
    kind: 'table',
    table: {
      rows: [
        {
          cells: [
            {
              content: [
                paragraph('Chiffre ', "d'affaires"),
                {
                  kind: 'heading',
                  heading: { level: 2, inlines: [{ kind: 'run', run: { text: '2026' } }] },
                },
              ],
            },
            {
              content: [
                {
                  kind: 'paragraph',
                  paragraph: {
                    inlines: [
                      {
                        kind: 'hyperlink',
                        hyperlink: {
                          href: 'https://example.test',
                          inlines: [{ kind: 'run', run: { text: '310' } }],
                        },
                      },
                    ],
                  },
                },
              ],
            },
          ],
        },
      ],
    },
  };
  expect(tableRows(twoBlocks, bounds(0, 0, 0, 1))).toEqual([["Chiffre d'affaires 2026", '310']]);
});

/** One cell holding the given inline nodes in one paragraph. */
function inlineCell(...inlines: unknown[]) {
  return { content: [{ kind: 'paragraph', paragraph: { inlines } }] };
}

const run = (text: string) => ({ kind: 'run', run: { text } });

it('never glues two figures the page shows apart into one nobody wrote', () => {
  const cells = [
    // One number written across two runs (half of it in bold) is still one number.
    inlineCell(run('1'), run('250')),
    // A tab, a line break or a picture between two numbers keeps them apart.
    inlineCell(run('12'), { kind: 'tab', tab: {} }, run('34')),
    inlineCell(run('12'), { kind: 'lineBreak', lineBreak: {} }, run('34')),
    inlineCell(run('12'), { kind: 'image', image: { alt: '99' } }, run('34')),
    // The items of a list and the cells of a nested table are apart too.
    {
      content: [
        {
          kind: 'list',
          list: {
            items: [
              { level: 0, marker: '1.', content: [paragraph('12')] },
              { level: 0, marker: '2.', content: [paragraph('34')] },
            ],
          },
        },
      ],
    },
    { content: [table([cell('12'), cell('34')])] },
  ];
  expect(tableRows({ kind: 'table', table: { rows: [{ cells }] } }, bounds(0, 0, 0, 5))).toEqual([
    ['1250', '12 34', '12 34', '12 34', '12 34', '12 34'],
  ]);
});

it('reads what a field shows: a computed total, a cross-reference, a citation', () => {
  const cells = [
    inlineCell({ kind: 'field', field: { instruction: '=SUM(ABOVE)', resultText: '1 430' } }),
    inlineCell(run('voir '), { kind: 'crossRef', crossRef: { resolvedText: 'Tableau 2' } }),
    inlineCell({ kind: 'citation', citation: { sourceIds: ['a'], displayText: '(Durand, 2024)' } }),
    // A note's mark is no word of the cell, and an extension holds no content.
    inlineCell(
      run('120'),
      { kind: 'footnoteRef', footnoteRef: { noteId: '7' } },
      {
        kind: 'ext.marker',
        ext: { run: { text: '999' } },
      }
    ),
  ];
  expect(tableRows({ kind: 'table', table: { rows: [{ cells }] } }, bounds(0, 0, 0, 3))).toEqual([
    ['1 430', 'voir Tableau 2', '(Durand, 2024)', '120'],
  ]);
});

it('places a merged cell where it starts and leaves the positions it covers empty', () => {
  const merged = table(
    [cell('Région', { rowSpan: 2 }), cell('2025', { colSpan: 2 })],
    [cell('S1'), cell('S2')],
    [cell('Nord'), cell('120'), cell('95')]
  );
  expect(tableRows(merged, bounds(0, 0, 2, 2))).toEqual([
    ['Région', '2025', ''],
    ['', 'S1', 'S2'],
    ['Nord', '120', '95'],
  ]);
});

it('reads an empty cell as an empty string', () => {
  expect(tableRows(table([cell('A'), cell('')]), bounds(0, 0, 0, 1))).toEqual([['A', '']]);
});

it.each([
  ['no node', null],
  ['a paragraph', paragraph('12')],
  ['a table without rows', { kind: 'table', table: {} }],
  ['a table whose rows are not rows', { kind: 'table', table: { rows: ['x', 3, null] } }],
])('yields no data for %s', (_name, node) => {
  expect(tableRows(node, bounds(0, 0, 3, 3))).toBeNull();
});

it('tells words that state a figure from words that state none, in any script', () => {
  expect(['12 ventes', '一月123万元', '１２３', '٣ عناصر'].map(holdsFigure)).toEqual([
    true,
    true,
    true,
    true,
  ]);
  expect(['', 'Aucun chiffre', 'deux ou trois'].map(holdsFigure)).toEqual([false, false, false]);
});

it('yields no data for bounds that select nothing of the table', () => {
  expect(tableRows(SALES, bounds(5, 0, 6, 2))).toBeNull();
  expect(tableRows(SALES, bounds(2, 2, 1, 1))).toBeNull();
});
