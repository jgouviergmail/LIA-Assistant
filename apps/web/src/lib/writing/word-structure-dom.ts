import type {
  NativeBorder,
  NativeCellStyle,
  NativeTable,
  NativeWordNode,
  WordBlock,
} from '@/types/writing';
import { wordInlineStyle } from './word-dom';

/** Stable leaf rows, independent of tables, cells and content-control wrappers. */
export function wordRows(field: HTMLElement): HTMLElement[] {
  return [...field.querySelectorAll<HTMLElement>('[data-word-index]')];
}

function borderValue(border: NativeBorder): string {
  const kind = border.kind === 'single' ? 'solid' : border.kind;
  return `${border.width_pt}pt ${kind} #${border.color}`;
}

function cellStyle(element: HTMLTableCellElement, style: NativeCellStyle = {}) {
  const text = wordInlineStyle(style);
  Object.assign(element.style, {
    ...text,
    backgroundColor: style.background ? `#${style.background}` : '',
    fontWeight: text.fontWeight || 'inherit',
    verticalAlign: style.vertical_align === 'center' ? 'middle' : style.vertical_align,
    padding: (style.padding_pt ?? [0, 5.4, 0, 5.4]).map(value => `${value}pt`).join(' '),
    overflowWrap: 'anywhere',
    textAlign: 'start',
  });
  for (const side of ['top', 'right', 'bottom', 'left'] as const) {
    const border = style.borders?.[side];
    if (border) element.style.setProperty(`border-${side}`, borderValue(border));
  }
  diagonalBorder(element, style);
}

function diagonalBorder(element: HTMLTableCellElement, style: NativeCellStyle) {
  const diagonal = style.borders?.tl2br ?? style.borders?.tr2bl;
  if (diagonal && diagonal.kind !== 'none') {
    const direction = style.borders?.tl2br ? 'to top right' : 'to top left';
    const color = `#${diagonal.color}`;
    element.style.backgroundImage = `linear-gradient(${direction}, transparent calc(50% - ${diagonal.width_pt / 2}pt), ${color} 50%, transparent calc(50% + ${diagonal.width_pt / 2}pt))`;
  }
}

function tableFrame(doc: Document, node: NativeTable) {
  const table = doc.createElement('table');
  Object.assign(table.style, {
    borderCollapse: 'collapse',
    tableLayout: 'fixed',
    width: node.width_pt ? `${node.width_pt}pt` : '100%',
    marginInlineStart: node.alignment === 'right' || node.alignment === 'center' ? 'auto' : '0',
    marginInlineEnd: node.alignment === 'center' ? 'auto' : '0',
  });
  const columns = doc.createElement('colgroup');
  const total = node.columns_pt.reduce((sum, width) => sum + width, 0);
  for (const width of node.columns_pt) {
    const column = doc.createElement('col');
    if (total) column.style.width = `${(width / total) * 100}%`;
    columns.append(column);
  }
  table.append(columns);
  return table;
}

/** Build only app-owned elements and whitelisted properties; never attach document markup. */
class WordStructureBuilder {
  readonly rows: HTMLElement[] = [];
  readonly placed = new Set<number>();
  readonly indices: Map<number, number>;
  constructor(
    readonly doc: Document,
    blocks: readonly WordBlock[]
  ) {
    this.indices = new Map(blocks.map((block, index) => [block.id, index]));
  }
  append(parent: HTMLElement, nodes: readonly NativeWordNode[]) {
    for (const node of nodes) {
      if (node.kind === 'table') this.appendTable(parent, node);
      else {
        const index = this.indices.get(node.id);
        if (index === undefined || this.placed.has(index)) continue;
        const row = this.doc.createElement('div');
        row.dataset.wordIndex = String(index);
        row.dataset.wordId = String(node.id);
        Object.assign(row.style, { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' });
        parent.append(row);
        this.rows[index] = row;
        this.placed.add(index);
      }
    }
  }
  private appendTable(parent: HTMLElement, node: NativeTable) {
    const doc = this.doc;
    const wrapper = doc.createElement('div');
    wrapper.dataset.wordTable = '';
    Object.assign(wrapper.style, {
      maxWidth: '100%',
      overflowX: 'auto',
      whiteSpace: 'normal',
      marginBlock: '0.5rem',
    });
    const table = tableFrame(doc, node);
    const body = doc.createElement('tbody');
    for (const row of node.rows) {
      const line = doc.createElement('tr');
      let column = 0;
      if (row.min_height_pt) line.style.height = `${row.min_height_pt}pt`;
      for (const cell of row.cells) {
        if (cell.column > column) line.append(gridGap(doc, cell.column - column));
        const element = doc.createElement(row.header ? 'th' : 'td');
        if (row.header) element.setAttribute('scope', 'col');
        element.colSpan = cell.column_span;
        element.rowSpan = cell.row_span ?? 1;
        cellStyle(element, cell.style);
        this.append(element, cell.children);
        // Word merge-continuation placeholders own IDs but draw no additional cell.
        if (cell.continuation) {
          element.dataset.wordContinuation = '';
          element.hidden = true;
        }
        line.append(element);
        column = cell.column + cell.column_span;
      }
      if (column < node.columns_pt.length)
        line.append(gridGap(doc, node.columns_pt.length - column));
      body.append(line);
    }
    table.append(body);
    wrapper.append(table);
    parent.append(wrapper);
  }
}

function gridGap(doc: Document, span: number) {
  const cell = doc.createElement('td');
  cell.colSpan = span;
  cell.setAttribute('aria-hidden', 'true');
  return cell;
}

export function buildWordStructure(
  field: HTMLElement,
  blocks: readonly WordBlock[],
  structure?: readonly NativeWordNode[]
): HTMLElement[] {
  const builder = new WordStructureBuilder(field.ownerDocument, blocks);
  field.replaceChildren();
  builder.append(field, structure ?? []);
  // Old API responses and new empty drafts use the same paragraph renderer.
  builder.append(
    field,
    blocks
      .filter((_, index) => !builder.placed.has(index))
      .map(block => ({ kind: 'paragraph', id: block.id }))
  );
  return builder.rows;
}

/** Empty merge placeholders remain addressable; any retained text stays visible. */
export function syncWordStructure(field: HTMLElement) {
  for (const cell of field.querySelectorAll<HTMLElement>('[data-word-continuation]')) {
    cell.hidden = !cell.textContent;
  }
}
