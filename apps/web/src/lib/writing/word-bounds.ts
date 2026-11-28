function words(text: string): [number, number][] {
  if (typeof Intl.Segmenter === 'function')
    return Array.from(new Intl.Segmenter(undefined, { granularity: 'word' }).segment(text))
      .filter(part => part.isWordLike)
      .map(part => [part.index, part.index + part.segment.length]);
  return Array.from(text.matchAll(/[\p{L}\p{N}\p{M}_]+/gu), match => [
    match.index,
    match.index + match[0].length,
  ]);
}

/** The word holding an offset (its two edges included), else the nearest word of the text. */
export function wordBounds(text: string, offset: number): [number, number] | null {
  let nearest: [number, number] | null = null;
  let distance = Infinity;
  for (const [start, end] of words(text)) {
    if (offset >= start && offset <= end) return [start, end];
    const gap = offset < start ? start - offset : offset - end;
    if (gap < distance) {
      nearest = [start, end];
      distance = gap;
    }
  }
  return nearest;
}

/** An offset strictly inside a word moves out to that word's start or end; any other stays. */
export function wordEdge(text: string, offset: number, side: 'start' | 'end'): number {
  for (const [start, end] of words(text))
    if (offset > start && offset < end) return side === 'start' ? start : end;
  return offset;
}
