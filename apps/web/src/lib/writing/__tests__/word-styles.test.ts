import { describe, expect, it } from 'vitest';
import { formatWordSelection, rebaseWordStyles } from '../word-styles';
import { formatWordParagraph, paragraphSections, wordLayout } from '../word-paragraphs';
import type { WordBlock } from '@/types/writing';

const block: WordBlock = { id: 0, text: '🌿 Before target after', editable: true, heading: null };

describe('native Word selection formatting', () => {
  it('keeps the caret in its native paragraph and preserves local properties on a whole-block change', () => {
    const local = formatWordParagraph(block, { start: 10, end: 16 }, { heading: 2 });
    const numbered = formatWordParagraph(local, { start: 12, end: 12 }, { list_kind: 'decimal' });
    const spaced = formatWordParagraph(
      numbered,
      { start: 0, end: block.text.length },
      { line_spacing: 1.5 }
    );
    expect(spaced.paragraph_formatting).toEqual({ line_spacing: 1.5 });
    expect(spaced.paragraph_styles).toEqual([
      { start: 10, end: 16, formatting: { heading: 2, list_kind: 'decimal' } },
    ]);
    const pieces = wordLayout(formatWordSelection(spaced, 7, 13, { italic: true }), 3);
    expect(pieces.map(p => [p.marker, block.text.slice(p.start, p.end)])).toEqual([
      ['', '🌿 Before '],
      ['4.', 'target'],
      ['', ' after'],
    ]);
    expect(pieces[1].runs.map(run => [run.start, run.end, run.formatting.italic])).toEqual([
      [10, 13, true],
      [13, 16, undefined],
    ]);
    expect(paragraphSections(local)[0].formatting.heading).toBeNull();
  });
  it('formats only selected words, composes emphasis and toggles without expanding scope', () => {
    const bold = formatWordSelection(block, 10, 16, { bold: true });
    expect(bold.styles).toEqual([{ start: 10, end: 16, formatting: { bold: true } }]);
    const italic = formatWordSelection(bold, 12, 16, { italic: true });
    expect(italic.styles).toEqual([
      { start: 10, end: 12, formatting: { bold: true } },
      { start: 12, end: 16, formatting: { bold: true, italic: true } },
    ]);
    expect(formatWordSelection(block, 0, 0, { bold: true })).toEqual(block);
  });

  it('keeps styles anchored when typing before them and inherits styles inside them', () => {
    const spans = [{ start: 10, end: 16, formatting: { bold: true } }];
    expect(rebaseWordStyles(block.text, 'Intro ' + block.text, spans)).toEqual([
      { ...spans[0], start: 16, end: 22 },
    ]);
    expect(rebaseWordStyles(block.text, block.text.replace('target', 'targets'), spans)).toEqual(
      spans
    );
    expect(rebaseWordStyles(block.text, block.text.replace('target', 'targXet'), spans)).toEqual([
      { ...spans[0], end: 17 },
    ]);
  });

  it('coalesces adjacent identical spans and keeps an untouched snapshot immutable', () => {
    const styled = formatWordSelection(block, 10, 12, { underline: true });
    expect(formatWordSelection(styled, 12, 16, { underline: true }).styles).toEqual([
      { start: 10, end: 16, formatting: { underline: true } },
    ]);
    expect(block.styles).toBeUndefined();
  });

  it('replaces a full emoji without creating a split UTF-16 boundary', () => {
    const spans = [{ start: 0, end: 2, formatting: { bold: true } }];
    expect(rebaseWordStyles('😀 end', '😁 end', spans)).toEqual(spans);
    expect(rebaseWordStyles('start 😀', 'start 😁', [{ ...spans[0], start: 6, end: 8 }])).toEqual([
      { ...spans[0], start: 6, end: 8 },
    ]);
  });
});
