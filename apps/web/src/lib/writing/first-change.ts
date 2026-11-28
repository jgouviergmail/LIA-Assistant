import type { WordBlock, WritingSnapshot } from '@/types/writing';
import { firstTextChange } from './text-changes';

/**
 * A place in a saved document: an offset in its text, counted inside one paragraph (`blockId`)
 * for a Word document.
 */
export interface WritingPlace {
  blockId?: number;
  offset: number;
}

function firstWordChange(
  before: readonly WordBlock[],
  after: readonly WordBlock[]
): WritingPlace | null {
  for (const [index, block] of after.entries()) {
    const old = before[index];
    if (old?.text === block.text) continue;
    // A paragraph the document did not have starts the change at its first character.
    return { blockId: block.id, offset: old ? (firstTextChange(old.text, block.text) ?? 0) : 0 };
  }
  // Only closing paragraphs were removed: the change starts where the document now ends.
  const last = after.at(-1);
  return last && before.length > after.length
    ? { blockId: last.id, offset: last.text.length }
    : null;
}

/** Where the document shows itself once a version is open in it: the start of what changed. */
export interface WritingLanding {
  /** The version the place counts in: a landing never applies to another one. */
  revision: number;
  /** Null when the words did not change: the document is shown as it stands. */
  place: WritingPlace | null;
}

const TYPED_IN = 'input, textarea, select, [contenteditable=""], [contenteditable="true"]';

/**
 * Whether the document may take the focus by itself: never on a touch screen, where a keyboard
 * would open over what just changed, and never from a field the person is typing in elsewhere.
 */
export function documentMayTakeFocus(root: HTMLElement): boolean {
  const owner = root.ownerDocument;
  if (owner.defaultView?.matchMedia?.('(pointer: coarse)').matches) return false;
  const active = owner.activeElement;
  return !active || root.contains(active) || !active.matches(TYPED_IN);
}

/**
 * Where a saved version first differs from the one before it: where an accepted proposal
 * starts. Null when their words are the same (a change of title or of formatting alone).
 */
export function firstChange(before: WritingSnapshot, after: WritingSnapshot): WritingPlace | null {
  if (after.document.format === 'docx')
    return firstWordChange(before.word_blocks ?? [], after.word_blocks ?? []);
  const offset = firstTextChange(before.text, after.text);
  return offset === null ? null : { offset };
}
