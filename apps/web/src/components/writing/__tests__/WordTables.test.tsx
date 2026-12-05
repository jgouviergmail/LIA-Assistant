import { useContext, useLayoutEffect, useRef } from 'react';
import { expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen, userEvent, within } from '@/__tests__/test-utils';
import { listOffsets } from '@/lib/writing/word-paragraphs';
import { paintWordContent } from '@/lib/writing/word-paint';
import { buildWordStructure, syncWordStructure } from '@/lib/writing/word-structure-dom';
import type { NativeWordNode, WordBlock } from '@/types/writing';
import { NativeWordLayout } from '../NativeWordLayout';
import { WordParagraphs } from '../WordParagraphs';

/** The paragraphs painted alone, as the Word surface paints them (no field, no controls). */
function Painted({ blocks }: { blocks: readonly WordBlock[] }) {
  const layout = useContext(NativeWordLayout);
  const body = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!body.current) return;
    const rows = buildWordStructure(body.current, blocks, layout?.structure);
    const offsets = listOffsets(blocks);
    for (const [index, block] of blocks.entries())
      paintWordContent(
        rows[index],
        block,
        offsets[index],
        layout?.paragraphs[block.id],
        layout?.pictureLabels
      );
    syncWordStructure(body.current);
  }, [blocks, layout]);
  return <div ref={body} />;
}

const blocks: WordBlock[] = [
  'Before',
  'Header',
  'Merged',
  'Before 🌱 target after',
  'Other',
  '',
  'After',
].map((text, id) => ({ id, text, editable: true, heading: null }));
const structure: NativeWordNode[] = [
  { kind: 'paragraph', id: 0 },
  {
    kind: 'table',
    columns_pt: [72, 72, 72],
    width_pt: 216,
    rows: [
      {
        header: true,
        cells: [
          {
            column: 0,
            column_span: 2,
            style: { background: '1F4E79', color: 'FFFFFF' },
            children: [{ kind: 'paragraph', id: 1 }],
          },
          { column: 2, column_span: 1, row_span: 2, children: [{ kind: 'paragraph', id: 2 }] },
        ],
      },
      {
        cells: [
          { column: 0, column_span: 1, children: [{ kind: 'paragraph', id: 3 }] },
          { column: 1, column_span: 1, children: [{ kind: 'paragraph', id: 4 }] },
          {
            column: 2,
            column_span: 1,
            continuation: true,
            children: [{ kind: 'paragraph', id: 5 }],
          },
        ],
      },
    ],
  },
  { kind: 'paragraph', id: 6 },
];

it('renders native table cells and merges while retaining every paragraph identity', () => {
  renderWithProviders(
    <NativeWordLayout.Provider value={{ paragraphs: [], structure }}>
      <Painted blocks={blocks} />
    </NativeWordLayout.Provider>
  );
  const table = screen.getByRole('table');
  expect(within(table).getAllByRole('row')).toHaveLength(2);
  expect(within(table).getByRole('columnheader', { name: 'Header' })).toHaveAttribute(
    'colspan',
    '2'
  );
  expect(within(table).getByRole('columnheader', { name: 'Merged' })).toHaveAttribute(
    'rowspan',
    '2'
  );
  expect(within(table).getByRole('cell', { name: 'Other' })).toBeVisible();
  expect(
    [...table.querySelectorAll('[data-word-index]')].map(node =>
      node.getAttribute('data-word-index')
    )
  ).toEqual(['1', '2', '3', '4', '5']);
  expect(screen.getByText('Before')).toBeVisible();
  expect(screen.getByText('After')).toBeVisible();
});

it('keeps table-cell selection scoped when formatting and inserting Unicode text', async () => {
  const user = userEvent.setup();
  const onReplace = vi.fn();
  const onSelect = vi.fn();
  renderWithProviders(
    <NativeWordLayout.Provider value={{ paragraphs: [], structure }}>
      <WordParagraphs
        lng="en"
        contentHeader={null}
        blocks={blocks}
        readOnly={false}
        onSelect={onSelect}
        onReplace={onReplace}
      />
    </NativeWordLayout.Provider>
  );
  const editor = screen.getByRole('textbox', { name: 'writing.content' });
  expect(within(editor).getByRole('table')).toBeVisible();
  await user.click(editor);
  const text = screen.getByText('Before 🌱 target after').firstChild;
  if (!text) throw new Error('Missing table-cell text');
  const range = document.createRange();
  range.setStart(text, 10);
  range.setEnd(text, 16);
  document.getSelection()?.removeAllRanges();
  document.getSelection()?.addRange(range);
  fireEvent.mouseUp(editor);
  expect(onSelect).toHaveBeenLastCalledWith(
    expect.objectContaining({ blockId: 3, start: 10, end: 16 })
  );
  await user.click(screen.getByText('writing.formatting.label'));
  await user.click(screen.getByRole('button', { name: 'writing.formatting.bold' }));
  const changed: WordBlock[] = onReplace.mock.lastCall?.[0];
  expect(changed[3].styles).toEqual([{ start: 10, end: 16, formatting: { bold: true } }]);
  expect(changed.filter((_, i) => i !== 3)).toEqual(blocks.filter((_, i) => i !== 3));
  expect(editor).toHaveFocus();
  fireEvent(
    editor,
    new InputEvent('beforeinput', {
      bubbles: true,
      cancelable: true,
      inputType: 'insertText',
      data: 'X',
    })
  );
  expect(onReplace.mock.lastCall?.[0][3].text).toBe('Before 🌱 X after');
});

it('draws a right-aligned TOC leader without adding or deleting source characters', () => {
  const text = '1.\tIntroduction\t2';
  const paragraph: WordBlock = { id: 0, text, editable: false, heading: null };
  const { container } = renderWithProviders(
    <NativeWordLayout.Provider
      value={{
        paragraphs: [
          {
            tabs: [
              { position_pt: 22, alignment: 'left', leader: 'none' },
              { position_pt: 453.1, alignment: 'right', leader: 'dot' },
            ],
          },
        ],
      }}
    >
      <Painted blocks={[paragraph]} />
    </NativeWordLayout.Provider>
  );
  expect(container.textContent).toBe(text);
  expect(container.querySelector('[data-word-leader="dot"]')).not.toBeNull();
  expect(container.querySelectorAll('[data-word-tab]')).toHaveLength(2);
});

it('suppresses only retained legacy property controls while preserving the stored text', () => {
  const text = '\t\t1.\tIntroduction\t2';
  const { container } = renderWithProviders(
    <NativeWordLayout.Provider
      value={{
        paragraphs: [
          {
            hidden_prefix: 2,
            tabs: [
              { position_pt: 22, alignment: 'left', leader: 'none' },
              { position_pt: 453.1, alignment: 'right', leader: 'dot' },
            ],
          },
        ],
      }}
    >
      <Painted blocks={[{ id: 0, text, editable: false, heading: null }]} />
    </NativeWordLayout.Provider>
  );
  expect(container.textContent).toBe(text);
  expect(container.querySelectorAll('[data-word-tab]')).toHaveLength(2);
  expect(container.querySelectorAll('[hidden]')).toHaveLength(2);
  expect(container.querySelector('[data-word-leader="dot"]')).not.toBeNull();
});

it('renders an embedded image at its source boundary without changing the editable text', () => {
  const { container } = renderWithProviders(
    <NativeWordLayout.Provider
      value={{
        paragraphs: [
          {
            pictures: [
              {
                offset: 2,
                data_url: 'data:image/png;base64,iVBORw0KGgo=',
                width_pt: 72,
                height_pt: 36,
                alt: 'Diagram',
              },
            ],
          },
        ],
      }}
    >
      <Painted blocks={[{ id: 0, text: 'ABCD', editable: false, heading: null }]} />
    </NativeWordLayout.Provider>
  );
  const image = screen.getByRole('img', { name: 'Diagram' });
  expect(image).toBeVisible();
  expect(container.textContent).toBe('ABCD');
  const range = document.createRange();
  range.selectNodeContents(container);
  range.setEndBefore(image);
  expect(range.toString()).toBe('AB');
});
