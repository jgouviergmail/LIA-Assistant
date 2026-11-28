import type { WordPoint, WordPassage } from './word-flow';
import { wordRows } from './word-structure-dom';

function locate(field: HTMLElement, node: Node, offset: number): WordPoint | null {
  const rows = wordRows(field);
  if (!rows.length || !field.contains(node)) return null;
  const row = (node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>(
    '[data-word-index]'
  );
  if (!row) {
    // A native selection may begin on the body, a table, a row or a cell boundary.
    const boundary = field.ownerDocument.createRange();
    boundary.setStart(node, offset);
    boundary.collapse(true);
    const next = rows.find(item => boundary.comparePoint(item, 0) >= 0);
    const target = next ?? rows[rows.length - 1];
    return {
      index: Number(target.dataset.wordIndex),
      offset: next ? 0 : target.textContent.length,
    };
  }
  if (!field.contains(row)) return null;
  const prefix = field.ownerDocument.createRange();
  prefix.selectNodeContents(row);
  prefix.setEnd(node, offset);
  return { index: Number(row.dataset.wordIndex), offset: prefix.toString().length };
}

export function readPassage(field: HTMLElement, range?: AbstractRange): WordPassage | null {
  const selection = field.ownerDocument.getSelection();
  const r = range ?? (selection?.rangeCount ? selection.getRangeAt(0) : null);
  if (!r) return null;
  const first = locate(field, r.startContainer, r.startOffset);
  const last = locate(field, r.endContainer, r.endOffset);
  return first && last ? { first, last } : null;
}

function pointNode(field: HTMLElement, { index, offset }: WordPoint): [Node, number] | null {
  const row = field.querySelector<HTMLElement>(`[data-word-index="${index}"]`);
  if (!row) return null;
  const walker = field.ownerDocument.createTreeWalker(row, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const size = node.textContent?.length ?? 0;
    if (offset <= size) return [node, offset];
    offset -= size;
  }
  return [row, row.childNodes.length];
}

export function selectPassage(field: HTMLElement, { first, last }: WordPassage) {
  const left = pointNode(field, first);
  const right = pointNode(field, last);
  if (!left || !right) return;
  const range = field.ownerDocument.createRange();
  range.setStart(...left);
  range.setEnd(...right);
  const selection = field.ownerDocument.getSelection();
  selection?.removeAllRanges();
  selection?.addRange(range);
}
