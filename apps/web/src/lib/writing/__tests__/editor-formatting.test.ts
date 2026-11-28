import { describe, expect, it } from 'vitest';
import { formatTextSelection } from '../formatting';

describe('formatting the editable source', () => {
  it('isolates a selected heading inside a sentence and keeps both neighbours as body text', () => {
    const edit = formatTextSelection('md', 'Before Title after', 7, 12, 'heading2');
    expect(edit.value).toBe('Before \n## Title\n after');
    expect(edit.value.slice(edit.start, edit.end)).toBe('## Title');
  });
  it.each([
    ['heading2', '##'],
    ['heading3', '###'],
  ] as const)('changes heading depth with %s and toggles it off', (command, marker) => {
    const source = 'Intro\n# Title\nEnd';
    const result = formatTextSelection('md', source, 6, 13, command);
    expect(result.value).toBe(`Intro\n${marker} Title\nEnd`);
    expect(formatTextSelection('md', result.value, result.start, result.end, command).value).toBe(
      'Intro\nTitle\nEnd'
    );
  });

  it('quotes and indents complete selected lines, retaining blank lines', () => {
    const quote = formatTextSelection('md', 'One\n\nTwo', 0, 8, 'quote');
    expect(quote.value).toBe('> One\n\n> Two');
    const indent = formatTextSelection('txt', 'One\nTwo', 0, 7, 'indent');
    expect(indent.value).toBe('\tOne\n\tTwo');
    expect(
      formatTextSelection('txt', indent.value, indent.start, indent.end, 'outdent').value
    ).toBe('One\nTwo');
  });

  it('inserts an empty heading at a caret and a separator without joining adjacent prose', () => {
    expect(formatTextSelection('md', '', 0, 0, 'heading').value).toBe('## ');
    expect(formatTextSelection('md', 'BeforeAfter', 6, 6, 'rule').value).toBe('Before\n---\nAfter');
    const code = formatTextSelection('md', 'A code sample', 2, 6, 'code');
    expect(code.value).toBe('A `code` sample');
    expect(formatTextSelection('md', code.value, code.start, code.end, 'code').value).toBe(
      'A code sample'
    );
  });

  it('escapes link labels and handles a large code selection without spreading arguments', () => {
    expect(formatTextSelection('md', '[label]\\path', 0, 12, 'link').value).toBe(
      '[\\[label\\]\\\\path]()'
    );
    const text = '` x '.repeat(30000);
    expect(formatTextSelection('md', text, 0, text.length, 'codeBlock').value).toBe(
      '```\n' + text + '\n```\n'
    );
  });
  it('offers headings, task lists and strike on the selected range only', () => {
    expect(formatTextSelection('md', 'Intro\nTitle\nEnd', 6, 11, 'heading1').value).toBe(
      'Intro\n# Title\nEnd'
    );
    expect(formatTextSelection('md', 'First\nSecond', 0, 5, 'tasks').value).toBe(
      '- [ ] First\nSecond'
    );
    expect(formatTextSelection('md', 'One two three', 4, 7, 'strike').value).toBe(
      'One ~~two~~ three'
    );
    expect(formatTextSelection('md', '  First\nSecond', 0, 7, 'outdent').value).toBe(
      'First\nSecond'
    );
  });

  it('inserts links and images without replacing the surrounding text', () => {
    expect(formatTextSelection('md', 'A link here', 2, 6, 'link')).toEqual({
      value: 'A [link]() here',
      start: 9,
      end: 9,
    });
    expect(formatTextSelection('md', 'A photo here', 2, 7, 'image').value).toBe(
      'A ![photo]() here'
    );
  });

  it('fences code safely and inserts a table at the caret', () => {
    const code = formatTextSelection('md', 'before\na ``` b\nafter', 7, 14, 'codeBlock');
    expect(code.value).toBe('before\n````\na ``` b\n````\nafter');
    expect(formatTextSelection('md', 'Intro\n', 6, 6, 'table').value).toContain('| --- | --- |');
  });
  it('keeps a Markdown selection inside its marks and can remove the marks again', () => {
    const marked = formatTextSelection('md', '🌿 Words remain', 3, 8, 'bold');
    expect(marked).toEqual({ value: '🌿 **Words** remain', start: 5, end: 10 });
    expect(formatTextSelection('md', marked.value, marked.start, marked.end, 'bold')).toEqual({
      value: '🌿 Words remain',
      start: 3,
      end: 8,
    });
  });

  it('removes bold from a combined Markdown style while preserving italics', () => {
    const italic = formatTextSelection('md', 'Words', 0, 5, 'italic');
    const combined = formatTextSelection('md', italic.value, italic.start, italic.end, 'bold');
    expect(combined.value).toBe('***Words***');
    expect(formatTextSelection('md', combined.value, combined.start, combined.end, 'bold')).toEqual(
      italic
    );
  });

  it('adds and removes a numbered list across separate paragraphs', () => {
    const source = 'One\n\nTwo';
    const list = formatTextSelection('md', source, 0, source.length, 'numbers');
    expect(list.value).toBe('1. One\n\n2. Two');
    expect(formatTextSelection('md', list.value, list.start, list.end, 'numbers').value).toBe(
      source
    );
  });

  it('does not include the next line when a selection ends at its first character', () => {
    expect(formatTextSelection('txt', 'One\nTwo\nThree', 0, 8, 'bullets')).toEqual({
      value: '• One\n• Two\nThree',
      start: 0,
      end: 11,
    });
  });

  it('leaves an insertion point inside the new Markdown formatting', () => {
    expect(formatTextSelection('md', 'A word', 2, 2, 'italic')).toEqual({
      value: 'A **word',
      start: 3,
      end: 3,
    });
    expect(formatTextSelection('txt', 'A word', 2, 6, 'bold').value).toBe('A word');
  });
});
