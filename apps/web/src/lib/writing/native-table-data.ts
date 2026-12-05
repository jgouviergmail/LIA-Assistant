/**
 * The words of the table cells a selection covers, row by row: the data a chart is drawn from.
 *
 * The native editor names the selected cells by their logical bounds; the table itself is read
 * from the editor's document API (a table node: rows of cells, each holding paragraphs of
 * runs). The node arrives from a third-party engine, so it is read defensively: anything that
 * is not the documented shape yields no data, never a throw.
 *
 * A merged cell stands at the logical position it starts on; the positions its span covers
 * are empty, as the reader sees them.
 */

/** Inclusive logical bounds of a selection of cells. */
export interface TableBounds {
  start: { rowIndex: number; columnIndex: number };
  end: { rowIndex: number; columnIndex: number };
}

type Shape = Record<string, unknown>;

/**
 * Whether words state at least one figure, in any script's digits. A chart of words alone
 * cannot exist: nothing is asked of a model for a selection that holds none.
 */
export function holdsFigure(text: string): boolean {
  return /\p{Nd}/u.test(text);
}

/** Keys of a node that describe how it looks or where it comes from, never what it says. */
const SILENT_KEYS: ReadonlySet<string> = new Set(['props', 'resolved', 'provenance', 'ext']);
/** Inline nodes drawn as white space, or as an object standing between two words. */
const SPACING_KINDS: ReadonlySet<string> = new Set(['tab', 'lineBreak', 'image', 'drawing']);
/** Where a field-like node keeps the words it shows (a computed total, a cross-reference). */
const SHOWN_TEXT_KEYS = ['resultText', 'resolvedText', 'displayText'] as const;

function isShape(value: unknown): value is Shape {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

/** The words a field-like payload shows, when it shows any. */
function shownText(payload: Shape): string | null {
  for (const key of SHOWN_TEXT_KEYS) {
    const value = payload[key];
    if (typeof value === 'string') return value;
  }
  return null;
}

/**
 * The words under a node, as a reader sees them.
 *
 * Neighbouring INLINES continue each other (a number may be split across two runs), except
 * where the page shows white space or an object between them. Neighbouring BLOCKS (the
 * paragraphs of a cell, the items of a list, the cells of a nested table) are apart: joined
 * without a space, « 12 » above « 34 » would read as a figure nobody wrote.
 */
function nodeText(node: unknown, glued = false): string {
  if (Array.isArray(node)) return node.map(child => nodeText(child)).join(glued ? '' : ' ');
  if (!isShape(node)) return '';
  if (typeof node.kind === 'string' && SPACING_KINDS.has(node.kind)) return ' ';
  const run = node.run;
  if (isShape(run) && typeof run.text === 'string') return run.text;
  return Object.entries(node)
    .filter(([key]) => !SILENT_KEYS.has(key))
    .map(([key, value]) =>
      isShape(value) ? (shownText(value) ?? nodeText(value)) : nodeText(value, key === 'inlines')
    )
    .join('');
}

/** A cell's words: its blocks apart, white space folded. */
function cellText(cell: Shape): string {
  return nodeText(list(cell.content)).replace(/\s+/g, ' ').trim();
}

function span(value: unknown): number {
  return typeof value === 'number' && Number.isInteger(value) && value > 1 ? value : 1;
}

interface PlacedCell {
  rowIndex: number;
  columnIndex: number;
  cell: Shape;
}

/** Every cell of a table at the logical position it starts on, merged cells accounted for. */
function placedCells(rows: unknown[]): PlacedCell[] {
  const placed: PlacedCell[] = [];
  // The logical columns a merged cell of an earlier row still covers, by row.
  const covered = new Map<number, Set<number>>();
  for (const [rowIndex, row] of rows.entries()) {
    const taken = covered.get(rowIndex) ?? new Set<number>();
    let columnIndex = 0;
    for (const cell of list(isShape(row) ? row.cells : null).filter(isShape)) {
      while (taken.has(columnIndex)) columnIndex += 1;
      const across = span(cell.colSpan);
      for (let below = 1; below < span(cell.rowSpan); below += 1) {
        const later = covered.get(rowIndex + below) ?? new Set<number>();
        for (let offset = 0; offset < across; offset += 1) later.add(columnIndex + offset);
        covered.set(rowIndex + below, later);
      }
      placed.push({ rowIndex, columnIndex, cell });
      columnIndex += across;
    }
  }
  return placed;
}

/**
 * The selected cells' words as rows.
 *
 * @param node - The table node the editor's document API returned.
 * @param bounds - The selection's inclusive logical bounds.
 * @returns One array per selected row, one string per selected column; null when the node is
 *   no table or the bounds select nothing of it.
 */
export function tableRows(node: unknown, bounds: TableBounds): string[][] | null {
  if (!isShape(node) || node.kind !== 'table' || !isShape(node.table)) return null;
  const { start, end } = bounds;
  const height = end.rowIndex - start.rowIndex + 1;
  const width = end.columnIndex - start.columnIndex + 1;
  if (!(height > 0 && width > 0)) return null;
  const selected = placedCells(list(node.table.rows)).filter(
    ({ rowIndex, columnIndex }) =>
      rowIndex >= start.rowIndex &&
      rowIndex <= end.rowIndex &&
      columnIndex >= start.columnIndex &&
      columnIndex <= end.columnIndex
  );
  if (selected.length === 0) return null;
  const rows = Array.from({ length: height }, () => Array.from({ length: width }, () => ''));
  for (const { rowIndex, columnIndex, cell } of selected)
    rows[rowIndex - start.rowIndex][columnIndex - start.columnIndex] = cellText(cell);
  return rows;
}
