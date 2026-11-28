import type { WordBlock, WritingSelection } from '@/types/writing';
import { rebaseWordRanges, rebaseWordStyles } from './word-styles';
import type { WordRange } from './word-dom';

export interface WordPoint {
  index: number;
  offset: number;
}
export interface WordPassage {
  first: WordPoint;
  last: WordPoint;
}

export function nativeSelection(
  blocks: readonly WordBlock[],
  { first, last }: WordPassage
): WritingSelection {
  return {
    blockId: blocks[first.index].id,
    ...(first.index !== last.index && { endBlockId: blocks[last.index].id }),
    start: first.offset,
    end: last.offset,
    sectionStart: 0,
    sectionEnd: blocks[first.index].text.length,
  };
}

export function passageEditable(blocks: readonly WordBlock[], { first, last }: WordPassage) {
  return blocks.slice(first.index, last.index + 1).every(block => block.editable);
}

export function mapPassage(
  blocks: readonly WordBlock[],
  { first, last }: WordPassage,
  transform: (block: WordBlock, range: WordRange, index: number) => WordBlock
): WordBlock[] {
  return blocks.map((block, index) => {
    if (index < first.index || index > last.index || !block.editable) return block;
    return transform(
      block,
      {
        start: index === first.index ? first.offset : 0,
        end: index === last.index ? last.offset : block.text.length,
      },
      index
    );
  });
}

export function withWordText(block: WordBlock, text: string): WordBlock {
  if (text === block.text) return block;
  return {
    ...block,
    text,
    styles: rebaseWordStyles(block.text, text, block.styles ?? []),
    paragraph_styles: rebaseWordRanges(block.text, text, block.paragraph_styles ?? []),
  };
}

/** Preserve the native paragraphs and table cells that own the selected words. */
export function replacePassage(blocks: readonly WordBlock[], passage: WordPassage, value: string) {
  const { first, last } = passage;
  const lines = value.replace(/\r\n?/g, '\n').split('\n');
  let caret = first;
  const next = mapPassage(blocks, passage, (block, range, index) => {
    const part = index - first.index;
    const inserted = index === last.index ? lines.slice(part).join('\n') : (lines[part] ?? '');
    if (part < lines.length) caret = { index, offset: range.start + inserted.length };
    return withWordText(
      block,
      block.text.slice(0, range.start) + inserted + block.text.slice(range.end)
    );
  });
  return { blocks: next, selection: { first: caret, last: caret } };
}
