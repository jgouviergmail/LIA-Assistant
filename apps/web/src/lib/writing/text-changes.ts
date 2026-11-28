/** Where two texts differ, as spans of the second: what the history comparison paints. */

export interface WritingChangeSpan {
  start: number;
  end: number;
  removed: string;
}

/** The largest pair of passages aligned word by word: a table of that many cells. */
const MAX_ALIGNMENT_CELLS = 65_536;
/** How many times a long passage is cut at the words it shares before it is told as one. */
const MAX_CUT_DEPTH = 24;
/** A token that names something: a word or a number, never white space or a sign. */
const WORD = /[\p{L}\p{M}\p{N}_]/u;

function alignment(before: readonly string[], after: readonly string[]): Uint32Array[] {
  const scores = Array.from({ length: before.length + 1 }, () => new Uint32Array(after.length + 1));
  // Preserving one word must outrank matching every space and punctuation mark.
  const wordWeight = Math.min(before.length, after.length) + 1;
  for (let old = before.length - 1; old >= 0; old -= 1) {
    const keepWeight = /[\p{L}\p{M}\p{N}\p{S}_]/u.test(before[old]) ? wordWeight : 1;
    for (let next = after.length - 1; next >= 0; next -= 1) {
      scores[old][next] =
        before[old] === after[next]
          ? scores[old + 1][next + 1] + keepWeight
          : Math.max(scores[old + 1][next], scores[old][next + 1]);
    }
  }
  return scores;
}

function alignedChanges(before: readonly string[], after: readonly string[], offset: number) {
  const scores = alignment(before, after);
  const spans: WritingChangeSpan[] = [];
  let current: WritingChangeSpan | undefined;
  let position = offset;
  let old = 0;
  let next = 0;
  while (old < before.length || next < after.length) {
    if (before[old] === after[next]) {
      current = undefined;
      position += after[next].length;
      old += 1;
      next += 1;
      continue;
    }
    if (!current) {
      current = { start: position, end: position, removed: '' };
      spans.push(current);
    }
    if (
      next === after.length ||
      (old < before.length && scores[old + 1][next] >= scores[old][next + 1])
    ) {
      current.removed += before[old++];
    } else {
      position += after[next++].length;
      current.end = position;
    }
  }
  return spans;
}

/** A word, a run of white space, or one sign: what two texts are compared by. */
function tokens(text: string): string[] {
  return text.match(/[\p{L}\p{M}\p{N}_]+|\s+|[^\s]/gu) ?? [];
}

/**
 * Where the second text first differs from the first: the offset, in the second, of the first
 * word, space or sign they do not share. Null when the two are the same text.
 */
export function firstTextChange(before: string, after: string): number | null {
  if (before === after) return null;
  const old = tokens(before);
  const next = tokens(after);
  let position = 0;
  for (let index = 0; index < next.length && old[index] === next[index]; index += 1)
    position += next[index].length;
  return position;
}

/** How many characters a run of tokens holds. */
function lengthOf(run: readonly string[]): number {
  let length = 0;
  for (const token of run) length += token.length;
  return length;
}

/** Where each token stands in a run, for the tokens the run holds exactly once. */
function singles(run: readonly string[]): Map<string, number> {
  const places = new Map<string, number>();
  const repeated = new Set<string>();
  run.forEach((token, index) => {
    if (repeated.has(token)) return;
    if (places.has(token)) {
      places.delete(token);
      repeated.add(token);
    } else places.set(token, index);
  });
  return places;
}

/**
 * Where two long passages surely meet: the words each of them holds exactly once, kept in the
 * order both give them (the longest chain in which no two cross). A passage too long to align
 * word by word is cut there and compared between the cuts, so that two corrections a page
 * apart stay two changes instead of one passage struck and written again.
 */
function landmarks(before: readonly string[], after: readonly string[]): [number, number][] {
  const next = singles(after);
  const pairs: [number, number][] = [];
  for (const [token, old] of singles(before)) {
    const place = next.get(token);
    // White space and signs meet everywhere: only a word says where a passage is.
    if (place !== undefined && WORD.test(token)) pairs.push([old, place]);
  }
  // Patience sorting: `tails[n]` is the pair ending the best chain of n + 1 pairs.
  const tails: number[] = [];
  const previous = new Int32Array(pairs.length).fill(-1);
  pairs.forEach(([, place], index) => {
    let low = 0;
    let high = tails.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (pairs[tails[middle]][1] < place) low = middle + 1;
      else high = middle;
    }
    if (low > 0) previous[index] = tails[low - 1];
    tails[low] = index;
  });
  const chain: [number, number][] = [];
  for (let index = tails.at(-1) ?? -1; index >= 0; index = previous[index])
    chain.push(pairs[index]);
  return chain.reverse();
}

/** How many tokens two runs share at their start and at their end. */
function sharedEnds(old: readonly string[], next: readonly string[]) {
  const shortest = Math.min(old.length, next.length);
  let leading = 0;
  while (leading < shortest && old[leading] === next[leading]) leading += 1;
  let trailing = 0;
  while (trailing < shortest - leading && old.at(-1 - trailing) === next.at(-1 - trailing))
    trailing += 1;
  return { leading, trailing };
}

/** The changes of a long passage, compared between the shared words it is cut at. */
function changesBetweenCuts(
  removed: readonly string[],
  inserted: readonly string[],
  cuts: readonly [number, number][],
  start: number,
  depth: number
): WritingChangeSpan[] {
  const spans: WritingChangeSpan[] = [];
  let position = start;
  let fromOld = 0;
  let fromNext = 0;
  const ends: [number, number][] = [...cuts, [removed.length, inserted.length]];
  for (const [toOld, toNext] of ends) {
    const between = inserted.slice(fromNext, toNext);
    for (const span of changesBetween(removed.slice(fromOld, toOld), between, position, depth))
      spans.push(span);
    // The shared word itself is kept: the next passage starts after it.
    position += lengthOf(between) + (inserted[toNext]?.length ?? 0);
    fromOld = toOld + 1;
    fromNext = toNext + 1;
  }
  return spans;
}

/** The changes between two runs of tokens, at their offsets in the second text. */
function changesBetween(
  old: readonly string[],
  next: readonly string[],
  start: number,
  depth: number
): WritingChangeSpan[] {
  const { leading, trailing } = sharedEnds(old, next);
  const position = start + lengthOf(next.slice(0, leading));
  const removed = old.slice(leading, old.length - trailing);
  const inserted = next.slice(leading, next.length - trailing);
  if (!removed.length && !inserted.length) return [];
  const both = removed.length > 0 && inserted.length > 0;
  if (both && (removed.length + 1) * (inserted.length + 1) <= MAX_ALIGNMENT_CELLS)
    return alignedChanges(removed, inserted, position);
  const cuts = both && depth < MAX_CUT_DEPTH ? landmarks(removed, inserted) : [];
  // Nothing to cut at: the whole passage is one change.
  if (!cuts.length)
    return [{ start: position, end: position + lengthOf(inserted), removed: removed.join('') }];
  return changesBetweenCuts(removed, inserted, cuts, position, depth + 1);
}

/** Describe the textual delta at its actual offsets in the proposed text. */
export function describeTextChanges(before: string, after: string, start = 0): WritingChangeSpan[] {
  return changesBetween(tokens(before), tokens(after), start, 0);
}
