import type {
  NativeParagraph,
  WordBlock,
  WordParagraphFormatting,
  WordParagraphSpan,
  WordStyleSpan,
} from '@/types/writing';
import type { WordRange } from './word-dom';
import { rebaseWordRanges, sameWordParagraph, wordSegments } from './word-styles';

/** A stable original block can contain several native paragraphs after a local style edit. */
export function paragraphSections(block: WordBlock): WordParagraphSpan[] {
  const result: WordParagraphSpan[] = [];
  const base = { heading: block.heading, ...block.paragraph_formatting };
  let offset = 0;
  for (const span of block.paragraph_styles ?? []) {
    if (offset < span.start) result.push({ start: offset, end: span.start, formatting: base });
    result.push({ ...span, formatting: { ...base, ...span.formatting } });
    offset = span.end;
  }
  if (!result.length || offset < block.text.length)
    result.push({ start: offset, end: block.text.length, formatting: base });
  return result;
}

export function paragraphAt(block: WordBlock, offset: number): WordParagraphSpan {
  const sections = paragraphSections(block);
  return sections.find(part => part.end > offset) ?? sections[sections.length - 1];
}

export function formatWordParagraph(
  block: WordBlock,
  range: WordRange,
  style: WordParagraphFormatting
): WordBlock {
  if (!block.editable) return block;
  const { start, end } = range.start === range.end ? paragraphAt(block, range.start) : range;
  const full = start === 0 && end === block.text.length;
  const base = full ? { ...block.paragraph_formatting, ...style } : block.paragraph_formatting;
  const spans: WordParagraphSpan[] = [];
  for (const part of paragraphSections(block)) {
    const cuts = [...new Set([part.start, part.end, start, end])]
      .filter(cut => cut >= part.start && cut <= part.end)
      .sort((a, b) => a - b);
    for (let i = 1; i < cuts.length; i++) {
      const left = cuts[i - 1],
        right = cuts[i];
      const effective =
        left >= start && right <= end ? { ...part.formatting, ...style } : part.formatting;
      const inherited = { heading: block.heading, ...base };
      const formatting: WordParagraphFormatting = Object.fromEntries(
        Object.entries(effective).filter(
          ([k, v]) => v != null && v !== inherited[k as keyof WordParagraphFormatting]
        )
      );
      if (!Object.keys(formatting).length) continue;
      const last = spans.at(-1);
      if (last && last.end === left && sameWordParagraph(last.formatting, formatting))
        last.end = right;
      else spans.push({ start: left, end: right, formatting });
    }
  }
  return { ...block, paragraph_formatting: base, paragraph_styles: spans };
}

export function sameParagraphSpans(
  a: readonly WordParagraphSpan[] = [],
  b: readonly WordParagraphSpan[] = []
) {
  return (
    a.length === b.length &&
    a.every(
      (span, i) =>
        span.start === b[i].start &&
        span.end === b[i].end &&
        sameWordParagraph(span.formatting, b[i].formatting)
    )
  );
}

/** Native decimal numbering is shared by the whole exported document. */
export function listOffsets(blocks: readonly WordBlock[]): number[] {
  let number = 0;
  return blocks.map(block => {
    const offset = number;
    for (const part of paragraphSections(block))
      if (part.formatting.list_kind === 'decimal') number++;
    return offset;
  });
}

function visibleCharacters(block: WordBlock, native?: NativeParagraph): WordStyleSpan[] {
  const direct = wordSegments(block);
  if (!native?.runs?.length) return direct;
  const inherited = rebaseWordRanges(native.sourceText ?? block.text, block.text, native.runs);
  const base = wordSegments({ ...block, formatting: null, styles: inherited });
  const result: WordStyleSpan[] = [];
  let i = 0,
    j = 0;
  while (i < direct.length && j < base.length) {
    const a = direct[i],
      b = base[j];
    const overrides = Object.fromEntries(Object.entries(a.formatting).filter(([, v]) => v != null));
    result.push({
      start: Math.max(a.start, b.start),
      end: Math.min(a.end, b.end),
      formatting: { ...b.formatting, ...overrides },
    });
    if (a.end <= b.end) i++;
    if (b.end <= a.end) j++;
  }
  return result;
}

/** Project paragraph and character boundaries in order, splitting each run only where needed. */
export function wordLayout(block: WordBlock, listOffset: number, native?: NativeParagraph) {
  const characters = visibleCharacters(block, native);
  let index = 0;
  return paragraphSections(block).map(part => {
    const runs: WordStyleSpan[] = [];
    while (index < characters.length && characters[index].start < part.end) {
      const run = characters[index];
      runs.push({
        ...run,
        start: Math.max(part.start, run.start),
        end: Math.min(part.end, run.end),
      });
      if (run.end > part.end) break;
      index++;
    }
    const kind = part.formatting.list_kind;
    const marker =
      kind === 'decimal'
        ? `${++listOffset}.`
        : kind === 'bullet'
          ? '•'
          : kind === 'none'
            ? ''
            : (native?.marker ?? '');
    return { ...part, runs, marker };
  });
}
