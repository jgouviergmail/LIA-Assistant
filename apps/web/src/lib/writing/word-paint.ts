import type {
  NativeParagraph,
  NativeWordPresentation,
  WordBlock,
  WordStyleSpan,
} from '@/types/writing';
import {
  needsFinalWordBreak,
  wordInlineStyle,
  wordLineStyle,
  wordParagraphStyle,
} from './word-dom';
import { wordLayout } from './word-paragraphs';
import { paintWordTabs } from './word-tabs-dom';
import { paintWordPictures } from './word-pictures-dom';

function paintRun(parent: HTMLElement, text: string, run: WordStyleSpan) {
  let offset = run.start;
  while (offset < run.end) {
    let end = run.end;
    const tab = text.indexOf('\t', offset);
    if (tab >= offset && tab < end) end = tab === offset ? offset + 1 : tab;
    const node = parent.ownerDocument.createElement('span');
    node.textContent = text.slice(offset, end);
    Object.assign(node.style, wordInlineStyle(run.formatting));
    parent.append(node);
    offset = end;
  }
}

/** Keep list markers out of the editable text and of all browser selection offsets. */
export function paintWordContent(
  field: HTMLElement,
  block: WordBlock,
  listOffset: number,
  native?: NativeParagraph,
  pictureLabels: NonNullable<NativeWordPresentation['pictureLabels']> = {
    image: '',
    unavailable: '',
  }
) {
  const sections = wordLayout(block, listOffset, native);
  field.replaceChildren();
  Object.assign(field.style, wordParagraphStyle());
  for (const part of sections) {
    const parent = sections.length === 1 ? field : field.ownerDocument.createElement('div');
    if (parent !== field) field.append(parent);
    Object.assign(parent.style, wordParagraphStyle(part.formatting, native));
    const line = parent.ownerDocument.createElement('div');
    Object.assign(line.style, wordLineStyle(part.formatting, native));
    parent.append(line);
    if (part.marker) {
      line.dataset.marker = part.marker + ' ';
      line.className =
        'before:inline-block before:indent-0 before:min-w-[var(--word-marker-width,1.25em)] before:content-[attr(data-marker)]';
      if (native?.hanging_pt)
        line.style.setProperty('--word-marker-width', `${native.hanging_pt}pt`);
    }
    for (const run of part.runs) paintRun(line, block.text, run);
    paintWordTabs(line, native, part.start);
    if (needsFinalWordBreak(block.text, part.start, part.end))
      line.append(parent.ownerDocument.createElement('br'));
  }
  paintWordPictures(field, native, pictureLabels);
}
