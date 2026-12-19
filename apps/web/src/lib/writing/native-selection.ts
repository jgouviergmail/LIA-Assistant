import type { SelectionTarget, SelectionPoint, DocumentStoryLocator } from 'superdoc/ui';
import type { WordBlock, WritingSelection, WritingSnapshot } from '@/types/writing';
import type { WritingPlace } from './first-change';
import { wordBounds, wordEdge } from './word-bounds';

type Anchor = NonNullable<WritingSnapshot['native_editor']>['anchors'][number];
type TextPoint = Extract<SelectionPoint, { kind: 'text' }>;
const body = (story: DocumentStoryLocator | undefined) => !story || story.storyType === 'body';

function endpoints(target: SelectionTarget | null): [TextPoint, TextPoint] | null {
  if (!target || !body(target.story) || target.coordinateSpace === 'tracked') return null;
  const { start, end } = target;
  return start.kind === 'text' && end.kind === 'text' && body(start.story) && body(end.story)
    ? [start, end]
    : null;
}

function selectedParts(
  selected: readonly Anchor[],
  first: TextPoint,
  last: TextPoint,
  blocks: readonly WordBlock[]
): string[] | null {
  const byId = new Map(blocks.map(block => [block.id, block]));
  const parts: string[] = [];
  for (const [index, anchor] of selected.entries()) {
    const block = byId.get(anchor.block_id);
    const from = index === 0 ? first.offset : 0;
    const to = index === selected.length - 1 ? last.offset : anchor.end - anchor.start;
    if (!block || from < 0 || to < from || to > anchor.end - anchor.start) return null;
    parts.push(block.text.slice(anchor.start + from, anchor.start + to));
  }
  return parts;
}

/**
 * The editor quotes a selection as its paragraphs joined by ONE separator character: a space
 * (measured on the engine: forty-six paragraphs quote as their text plus forty-five spaces).
 * The separator carries no identity, so any single white-space character is accepted there,
 * while every paragraph's own text stays compared exactly.
 */
function quotes(parts: readonly string[], quoted: string): boolean {
  let at = 0;
  for (const [index, part] of parts.entries()) {
    if (index > 0) {
      if (!/^\s$/.test(quoted.charAt(at))) return false;
      at += 1;
    }
    if (!quoted.startsWith(part, at)) return false;
    at += part.length;
  }
  return at === quoted.length;
}

interface Bound {
  /** The physical paragraphs the range covers, in document order. */
  selected: readonly Anchor[];
  first: TextPoint;
  last: TextPoint;
}

/** Bind only an exact current native range; a selected word is never its identity. */
function bind(
  target: SelectionTarget | null,
  quoted: string,
  anchors: readonly Anchor[],
  blocks: readonly WordBlock[]
): Bound | null {
  const points = endpoints(target);
  if (!points) return null;
  const [start, end] = points;
  if (new Set(anchors.map(anchor => anchor.node_id)).size !== anchors.length) return null;
  const si = anchors.findIndex(anchor => anchor.node_id === start.blockId);
  const ei = anchors.findIndex(anchor => anchor.node_id === end.blockId);
  if (si < 0 || ei < 0) return null;
  const reverse = si > ei || (si === ei && start.offset > end.offset);
  const first = reverse ? end : start,
    last = reverse ? start : end;
  const selected = anchors.slice(Math.min(si, ei), Math.max(si, ei) + 1);
  const parts = selectedParts(selected, first, last, blocks);
  return parts && quotes(parts, quoted) ? { selected, first, last } : null;
}

/** The saved passage a native range designates, or null when it cannot be told exactly. */
export function nativeWritingSelection(
  target: SelectionTarget | null,
  quoted: string,
  anchors: readonly Anchor[],
  blocks: readonly WordBlock[]
): WritingSelection | null {
  const bound = bind(target, quoted, anchors, blocks);
  if (!bound) return null;
  const { selected, first, last } = bound;
  const a = selected[0],
    b = selected[selected.length - 1];
  // The active block is the one the selection starts in, whatever it reaches.
  const origin = blocks.find(block => block.id === a.block_id);
  if (!origin) return null;
  return {
    blockId: a.block_id,
    ...(b.block_id !== a.block_id && { endBlockId: b.block_id }),
    start: a.start + first.offset,
    end: b.start + last.offset,
    sectionStart: 0,
    sectionEnd: origin.text.length,
  };
}

/**
 * The point of the page a place of the saved text stands at: the paragraph bound to its block,
 * and the offset counted inside that paragraph. Null when no paragraph of the page is bound to
 * the place (a block the page does not show as saved, or a document with no binding at all).
 */
export function nativePointAt(place: WritingPlace, anchors: readonly Anchor[]): TextPoint | null {
  const inside = anchors.filter(
    anchor =>
      anchor.block_id === place.blockId &&
      anchor.start <= place.offset &&
      place.offset <= anchor.end
  );
  // Where two physical paragraphs of one block meet, the place opens the second.
  const anchor = inside.find(candidate => place.offset < candidate.end) ?? inside.at(-1);
  return anchor
    ? { kind: 'text', blockId: anchor.node_id, offset: place.offset - anchor.start }
    : null;
}

/**
 * The range a finger draws from the word it pressed to the point it has reached, whichever
 * comes first in the document: the pressed word stays inside it either way, as on any phone.
 * The two are ordered by the paragraphs the page binds; a point the page cannot place is taken
 * as reached forward.
 */
export function nativeDrawnTarget(
  pressed: SelectionTarget,
  reached: SelectionPoint,
  anchors: readonly Anchor[]
): SelectionTarget {
  const story = pressed.story && { story: pressed.story };
  const ends = endpoints(pressed);
  if (!ends || reached.kind !== 'text') {
    return { kind: 'selection', start: pressed.start, end: reached, ...story };
  }
  const [start, end] = ends;
  const order = (point: TextPoint) => anchors.findIndex(anchor => anchor.node_id === point.blockId);
  const [at, from] = [order(reached), order(start)];
  const before =
    at >= 0 && from >= 0 && (at < from || (at === from && reached.offset < start.offset));
  return before
    ? { kind: 'selection', start: reached, end, ...story }
    : { kind: 'selection', start, end: reached, ...story };
}

/** A text range the editor shows selected: its endpoints differ, or it quotes characters. */
export function nativeRangeSelected(target: SelectionTarget | null, quoted: string): boolean {
  if (!target) return false;
  const { start, end } = target;
  if (start.kind !== 'text' || end.kind !== 'text') return true;
  return quoted.length > 0 || start.blockId !== end.blockId || start.offset !== end.offset;
}

/**
 * The same range with both ends moved out to the words they cut, and a bare caret widened to
 * its word: what a finger means, which cannot aim at a character. Null when the range cannot
 * be bound to the saved text, or already stands on word edges.
 */
export function nativeWordTarget(
  target: SelectionTarget | null,
  quoted: string,
  anchors: readonly Anchor[],
  blocks: readonly WordBlock[]
): SelectionTarget | null {
  const bound = bind(target, quoted, anchors, blocks);
  if (!bound) return null;
  const { selected, first, last } = bound;
  const text = (anchor: Anchor) =>
    blocks.find(block => block.id === anchor.block_id)?.text.slice(anchor.start, anchor.end) ?? '';
  const a = selected[0],
    b = selected[selected.length - 1];
  const caret = a === b && first.offset === last.offset;
  const word = caret ? wordBounds(text(a), first.offset) : null;
  if (caret && !word) return null;
  const from = word ? word[0] : wordEdge(text(a), first.offset, 'start');
  const to = word ? word[1] : wordEdge(text(b), last.offset, 'end');
  if (from === first.offset && to === last.offset) return null;
  return {
    kind: 'selection',
    start: { ...first, offset: from },
    end: { ...last, offset: to },
    ...(target?.story && { story: target.story }),
  };
}
