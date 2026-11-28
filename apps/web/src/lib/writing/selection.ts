import type { WritingSelection } from '@/types/writing';

/** Resolve visible text selection and a structural section without reading the DOM outside the editor. */
export function describeWritingSelection(
  field: HTMLTextAreaElement,
  markdown: boolean,
  blockId?: number
): WritingSelection {
  const { selectionStart: start, selectionEnd: end, value } = field;
  if (blockId !== undefined)
    return { blockId, start, end, sectionStart: 0, sectionEnd: value.length };
  const headings = markdown ? writingHeadings(value) : [];
  const boundaries = headings.length
    ? headings.map(heading => heading.offset)
    : paragraphBoundaries(value);
  const sectionStart = boundaries.findLast(offset => offset <= start) ?? 0;
  const next = boundaries.find(offset => offset > start) ?? value.length;
  // The blank lines parting a section from the next one belong to neither: a rewrite that
  // carried them could return without them and join two paragraphs, or unmake a heading.
  const sectionEnd = sectionStart + value.slice(sectionStart, next).trimEnd().length;
  return { start, end, sectionStart, sectionEnd };
}

/** Two descriptions of one passage: the same state, whichever object carries it. */
export function sameWritingSelection(
  a: WritingSelection | null,
  b: WritingSelection | null
): boolean {
  if (a === null || b === null) return a === b;
  return (
    a.blockId === b.blockId &&
    a.endBlockId === b.endBlockId &&
    a.start === b.start &&
    a.end === b.end &&
    a.sectionStart === b.sectionStart &&
    a.sectionEnd === b.sectionEnd
  );
}

function paragraphBoundaries(text: string): number[] {
  return Array.from(text.matchAll(/\n{2,}/g), match => match.index + match[0].length);
}

interface WritingHeading {
  offset: number;
  level: number;
  title: string;
}

export function writingHeadings(text: string): WritingHeading[] {
  let fence: string | null = null;
  let offset = 0;
  const headings: WritingHeading[] = [];
  for (const line of text.split('\n')) {
    const marker = /^ {0,3}(`{3,}|~{3,})/.exec(line)?.[1];
    if (marker) {
      if (fence === null) fence = marker;
      else if (marker.startsWith(fence) && /^ {0,3}(`+|~+)\s*$/.test(line)) fence = null;
    } else if (fence === null) {
      const heading = /^ {0,3}(#{1,6})[ \t]+(.+)$/.exec(line);
      const title = heading?.[2]?.replace(/[ \t]+#+[ \t]*$/, '').trim();
      if (heading && title) headings.push({ offset, level: heading[1].length, title });
    }
    offset += line.length + 1;
  }
  return headings;
}

export function nextWritingMatch(text: string, query: string, after: number) {
  if (!query) return null;
  const forward = text.indexOf(query, after);
  const start = forward >= 0 ? forward : text.indexOf(query);
  return start < 0 ? null : { start, end: start + query.length };
}
