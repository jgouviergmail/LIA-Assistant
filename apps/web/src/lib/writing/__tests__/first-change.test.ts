import { afterEach, describe, expect, it, vi } from 'vitest';
import type { WordBlock, WritingSnapshot } from '@/types/writing';
import { documentMayTakeFocus, firstChange } from '../first-change';
import { firstTextChange } from '../text-changes';

function snapshot(
  format: 'md' | 'docx',
  content: string | readonly string[],
  revision = 1
): WritingSnapshot {
  const paragraphs = typeof content === 'string' ? [content] : content;
  const word_blocks: WordBlock[] | undefined =
    format === 'docx'
      ? paragraphs.map((text, id) => ({ id, text, editable: true, heading: null }))
      : undefined;
  return {
    document: {
      id: 'doc',
      title: 'Notes',
      format,
      revision,
      created_at: '2026-11-26T10:00:00Z',
      updated_at: '2026-11-26T10:00:00Z',
      archived: false,
      has_original: false,
    },
    text: paragraphs.join('\n'),
    ...(word_blocks && { word_blocks }),
  };
}

describe('where a text first differs from the one before', () => {
  it('is the start of the first word, space or sign the two do not share', () => {
    // The whole changed word, never the letter inside it where the spellings part.
    expect(firstTextChange('The color is red', 'The colour is red')).toBe(4);
    expect(firstTextChange('One two', 'One, two')).toBe(3);
    expect(firstTextChange('', 'Anything')).toBe(0);
  });

  it('is the end of the text when only its last words were removed', () => {
    expect(firstTextChange('Kept words, then removed ones', 'Kept words')).toBe(10);
  });

  it('is nowhere when the two are the same text', () => {
    expect(firstTextChange('Same', 'Same')).toBeNull();
  });
});

describe('where an accepted version starts', () => {
  it('is an offset in the text of a text or Markdown document', () => {
    const before = snapshot('md', '# Title\n\nA typo here');
    const after = snapshot('md', '# Title\n\nA word here', 2);

    expect(firstChange(before, after)).toEqual({ offset: 11 });
  });

  it('is counted inside the first paragraph a Word document changed', () => {
    const before = snapshot('docx', ['Unchanged', 'The color is red', 'Last']);
    const after = snapshot('docx', ['Unchanged', 'The colour is red', 'Last'], 2);

    expect(firstChange(before, after)).toEqual({ blockId: 1, offset: 4 });
  });

  it('is the first character of a paragraph the document did not have', () => {
    const before = snapshot('docx', ['One', 'Two']);

    // Added in the middle: the paragraph that takes its place opens the change.
    expect(firstChange(before, snapshot('docx', ['One', 'New', 'Two'], 2))).toEqual({
      blockId: 1,
      offset: 0,
    });
    // Added at the end: nothing stood there before.
    expect(firstChange(before, snapshot('docx', ['One', 'Two', 'Three'], 2))).toEqual({
      blockId: 2,
      offset: 0,
    });
  });

  it('is where the document now ends when only closing paragraphs were removed', () => {
    const before = snapshot('docx', ['One', 'Two', 'Three']);

    expect(firstChange(before, snapshot('docx', ['One', 'Two'], 2))).toEqual({
      blockId: 1,
      offset: 3,
    });
  });

  it('is nowhere when the words did not change', () => {
    expect(firstChange(snapshot('md', 'Same'), snapshot('md', 'Same', 2))).toBeNull();
    expect(
      firstChange(snapshot('docx', ['Same', 'Words']), snapshot('docx', ['Same', 'Words'], 2))
    ).toBeNull();
  });
});

describe('the document taking the focus by itself', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.body.replaceChildren();
  });

  function page() {
    const root = document.createElement('div');
    const inside = document.createElement('textarea');
    const elsewhere = document.createElement('textarea');
    const button = document.createElement('button');
    root.append(inside);
    document.body.append(root, elsewhere, button);
    return { root, inside, elsewhere, button };
  }

  it('is allowed from a button, from nowhere, and from inside the document itself', () => {
    const { root, inside, button } = page();

    expect(documentMayTakeFocus(root)).toBe(true);
    button.focus();
    expect(documentMayTakeFocus(root)).toBe(true);
    inside.focus();
    expect(documentMayTakeFocus(root)).toBe(true);
  });

  it('is refused while the person types in a field elsewhere', () => {
    const { root, elsewhere } = page();
    elsewhere.focus();

    expect(documentMayTakeFocus(root)).toBe(false);
  });

  it('is refused on a touch screen, where a keyboard would open over what changed', () => {
    const { root } = page();
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }));

    expect(documentMayTakeFocus(root)).toBe(false);
  });
});
