type InlineFormat = 'bold' | 'italic' | 'code' | 'strike';
type LineFormat =
  | 'heading'
  | 'heading1'
  | 'heading2'
  | 'heading3'
  | 'bullets'
  | 'numbers'
  | 'quote'
  | 'indent'
  | 'outdent'
  | 'tasks';
type InsertFormat = 'link' | 'image' | 'codeBlock' | 'table' | 'rule';
export type TextFormat = InlineFormat | LineFormat | InsertFormat;
type TextDocumentFormat = 'txt' | 'md';

export const TEXT_FORMATS: Readonly<Record<TextDocumentFormat, readonly TextFormat[]>> = {
  txt: ['bullets', 'numbers', 'indent', 'outdent'],
  md: [
    'heading1',
    'heading2',
    'heading3',
    'bold',
    'italic',
    'strike',
    'bullets',
    'numbers',
    'tasks',
    'quote',
    'code',
    'codeBlock',
    'link',
    'image',
    'table',
    'rule',
    'indent',
    'outdent',
    'heading',
  ],
};

const INLINE: Readonly<Record<InlineFormat, string>> = {
  bold: '**',
  italic: '*',
  code: '`',
  strike: '~~',
};
const INSERT: readonly TextFormat[] = ['link', 'image', 'codeBlock', 'table', 'rule'];

export interface TextFormatEdit {
  value: string;
  start: number;
  end: number;
}

function isInline(command: TextFormat): command is InlineFormat {
  return Object.hasOwn(INLINE, command);
}

function inlineEdit(value: string, start: number, end: number, mark: string): TextFormatEdit {
  const size = mark.length;
  const before = value.slice(0, start);
  const words = value.slice(start, end);
  const after = value.slice(end);
  const exactlySurrounded = (delimiter: string) => {
    const longer = delimiter + delimiter[0];
    return (
      before.endsWith(delimiter) &&
      after.startsWith(delimiter) &&
      !before.endsWith(longer) &&
      !after.startsWith(longer)
    );
  };
  const alreadyMarked = exactlySurrounded(mark) || (mark[0] === '*' && exactlySurrounded('***'));
  return alreadyMarked
    ? {
        value: before.slice(0, -size) + words + after.slice(size),
        start: start - size,
        end: end - size,
      }
    : { value: before + mark + words + mark + after, start: start + size, end: end + size };
}

function lineTemplate(format: TextDocumentFormat, command: LineFormat) {
  switch (command) {
    case 'heading1':
      return { existing: /^#{1,6} /, active: /^# /, prefix: () => '# ' };
    case 'heading3':
      return { existing: /^#{1,6} /, active: /^### /, prefix: () => '### ' };
    case 'heading2':
    case 'heading':
      return { existing: /^#{1,6} /, active: /^## /, prefix: () => '## ' };
    case 'bullets': {
      const bullet = format === 'md' ? '- ' : '• ';
      return { existing: format === 'md' ? /^- / : /^• /, prefix: () => bullet };
    }
    case 'numbers':
      return { existing: /^\d+\. /, prefix: (index: number) => `${index + 1}. ` };
    case 'quote':
      return { existing: /^> /, prefix: () => '> ' };
    case 'indent':
      return { existing: /^\t/, prefix: () => '\t' };
    case 'outdent':
      return { existing: /^(\t| {1,4})/, prefix: () => '' };
    case 'tasks':
      return { existing: /^- \[[ xX]\] /, prefix: () => '- [ ] ' };
  }
}

function lineEdit(
  format: TextDocumentFormat,
  value: string,
  start: number,
  end: number,
  command: LineFormat
): TextFormatEdit {
  const selected = start < end;
  const left = selected ? start : value.slice(0, start).lastIndexOf('\n') + 1;
  const lastSelected = end > start && value[end - 1] === '\n' ? end - 1 : end;
  const nextLine = value.indexOf('\n', lastSelected);
  const right = selected ? lastSelected : nextLine < 0 ? value.length : nextLine;
  const original = value.slice(left, right);
  const lines = original.split('\n');
  const { existing, active, prefix } = lineTemplate(format, command);
  const nonempty = lines.filter(Boolean);
  const remove = nonempty.length > 0 && nonempty.every(line => (active ?? existing).test(line));
  let index = 0;
  const updated = lines
    .map(line => {
      if (!line && lines.length > 1) return line;
      const body = line.replace(existing, '');
      return remove ? body : prefix(index++) + body;
    })
    .join('\n');
  if (updated === original) return { value, start, end };
  const before = value.slice(0, left);
  const after = value.slice(right);
  if (selected) {
    const lead = before && !before.endsWith('\n') ? '\n' : '';
    const tail = after && !after.startsWith('\n') ? '\n' : '';
    const selectedStart = left + lead.length;
    return {
      value: before + lead + updated + tail + after,
      start: selectedStart,
      end: selectedStart + updated.length,
    };
  }
  const caret = Math.max(left, start + updated.length - original.length);
  return { value: before + updated + after, start: caret, end: caret };
}

function isInsertion(command: TextFormat): command is InsertFormat {
  return INSERT.includes(command);
}

function insertMarkup(
  value: string,
  start: number,
  end: number,
  command: InsertFormat
): TextFormatEdit {
  const selected = value.slice(start, end);
  if (command === 'link' || command === 'image') {
    const prefix = command === 'image' ? '![' : '[';
    const words = selected.replaceAll('\\', '\\\\').replaceAll('[', '\\[').replaceAll(']', '\\]');
    const inserted = `${prefix}${words}]()`;
    const caret = start + inserted.length - 1;
    return { value: value.slice(0, start) + inserted + value.slice(end), start: caret, end: caret };
  }
  let fenceSize = 3;
  for (const match of selected.matchAll(/`+/g))
    fenceSize = Math.max(fenceSize, match[0].length + 1);
  const fence = '`'.repeat(fenceSize);
  const templates = {
    codeBlock: `${fence}\n${selected}\n${fence}`,
    table: '|  |  |\n| --- | --- |\n|  |  |',
    rule: '---',
  };
  const before = start > 0 && value[start - 1] !== '\n' ? '\n' : '';
  const after = value[end] === '\n' ? '' : '\n';
  const inserted = before + templates[command] + after;
  return {
    value: value.slice(0, start) + inserted + value.slice(end),
    start: start + before.length,
    end: start + inserted.length - after.length,
  };
}

/** Format the textarea source and keep a usable selection for the next action. */
export function formatTextSelection(
  format: TextDocumentFormat,
  value: string,
  start: number,
  end: number,
  command: TextFormat
): TextFormatEdit {
  if (!TEXT_FORMATS[format].includes(command)) return { value, start, end };
  if (isInsertion(command)) return insertMarkup(value, start, end, command);
  return isInline(command)
    ? inlineEdit(value, start, end, INLINE[command])
    : lineEdit(format, value, start, end, command);
}
