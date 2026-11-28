import { describe, expect, it } from 'vitest';
import { describeWritingSelection, nextWritingMatch, writingHeadings } from '../selection';

describe('document navigation', () => {
  it('uses the same visible headings for the outline and the current section', () => {
    const value = '# Overview\n```md\n# Example only\n```\n## Résumé ##\nOne sentence\n## Next\n';
    const start = value.indexOf('## Résumé');
    const end = value.indexOf('## Next');
    const editor = document.createElement('textarea');
    editor.value = value;
    editor.setSelectionRange(value.indexOf('One sentence'), value.indexOf('One sentence'));

    expect(writingHeadings(value)).toEqual([
      { offset: 0, level: 1, title: 'Overview' },
      { offset: start, level: 2, title: 'Résumé' },
      { offset: end, level: 2, title: 'Next' },
    ]);
    expect(describeWritingSelection(editor, true)).toMatchObject({
      sectionStart: start,
      sectionEnd: end - 1,
    });
    expect(value.slice(start, end - 1)).toBe('## Résumé ##\nOne sentence');
  });

  it('ends the current section before the blank lines that part it from the next one', () => {
    const editor = document.createElement('textarea');
    const text = 'First paragraph.  \n\n\nSecond one.\n\nThird.\n';
    editor.value = text;
    const section = (at: number, markdown = false) => {
      editor.setSelectionRange(at, at);
      const { sectionStart, sectionEnd } = describeWritingSelection(editor, markdown);
      return text.slice(sectionStart, sectionEnd);
    };
    expect(section(3)).toBe('First paragraph.');
    expect(section(text.indexOf('Second'))).toBe('Second one.');
    expect(section(text.indexOf('Third') + 2)).toBe('Third.');
    // A cursor on the separating blank line belongs to the paragraph above it.
    expect(section(text.indexOf('\n\n') + 1)).toBe('First paragraph.');

    const markdown = '# A\n\ntext a\n\n## B\n\ntext b';
    editor.value = markdown;
    editor.setSelectionRange(markdown.indexOf('text a'), markdown.indexOf('text a'));
    const first = describeWritingSelection(editor, true);
    expect(markdown.slice(first.sectionStart, first.sectionEnd)).toBe('# A\n\ntext a');
    // The heading that follows keeps the blank lines a rewrite could have swallowed.
    expect(markdown.slice(first.sectionEnd)).toBe('\n\n## B\n\ntext b');

    editor.value = '   \n\n';
    editor.setSelectionRange(1, 1);
    expect(describeWritingSelection(editor, false)).toMatchObject({
      sectionStart: 0,
      sectionEnd: 0,
    });
  });

  it('finds the next exact occurrence after the cursor and wraps without losing UTF-16 offsets', () => {
    const value = '🍊 orange, puis orange';
    const second = value.lastIndexOf('orange');
    expect(nextWritingMatch(value, 'orange', 4)).toEqual({ start: second, end: second + 6 });
    expect(nextWritingMatch(value, 'orange', second + 6)).toEqual({ start: 3, end: 9 });
    expect(nextWritingMatch(value, 'Orange', 0)).toBeNull();
    expect(nextWritingMatch(value, '', 0)).toBeNull();
  });
});
