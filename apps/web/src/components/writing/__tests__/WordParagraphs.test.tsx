import { expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, fireEvent } from '@/__tests__/test-utils';
import { WordParagraphs } from '../WordParagraphs';

it('presents every imported paragraph in one document and captures a selection crossing paragraphs', () => {
  const blocks = Array.from({ length: 26 }, (_, id) => ({
    id,
    text: `Paragraph ${id}`,
    editable: true,
    heading: null,
  }));
  const onSelect = vi.fn();
  renderWithProviders(
    <WordParagraphs
      lng="en"
      contentHeader={null}
      blocks={blocks}
      readOnly={false}
      onSelect={onSelect}
      onReplace={vi.fn()}
    />
  );
  const fields = screen.getAllByRole('textbox');
  expect(fields).toHaveLength(1);
  expect(fields[0]).toHaveTextContent('Paragraph 25');
  const first = screen.getByText('Paragraph 19').firstChild!;
  const last = screen.getByText('Paragraph 20').firstChild!;
  const range = document.createRange();
  range.setStart(first, 4);
  range.setEnd(last, 2);
  document.getSelection()?.removeAllRanges();
  document.getSelection()?.addRange(range);
  fireEvent.mouseUp(fields[0]);
  expect(onSelect).toHaveBeenLastCalledWith(
    expect.objectContaining({ blockId: 19, endBlockId: 20, start: 4, end: 2 })
  );
});

it('sends only the selected interval to character formatting and restores focus', async () => {
  const user = userEvent.setup();
  const onReplace = vi.fn();
  renderWithProviders(
    <WordParagraphs
      lng="en"
      contentHeader={null}
      blocks={[{ id: 0, text: 'One two three', editable: true, heading: null }]}
      readOnly={false}
      onSelect={vi.fn()}
      onReplace={onReplace}
    />
  );
  const editor = screen.getByRole('textbox', { name: 'writing.content' });
  await user.click(editor);
  // jsdom does not move a contenteditable caret with arrow keys; browser journeys do.
  const text = screen.getByText('One two three').firstChild;
  if (!text) throw new Error('Missing paragraph text');
  const selection = document.getSelection();
  const range = document.createRange();
  range.setStart(text, 4);
  range.setEnd(text, 7);
  selection?.removeAllRanges();
  selection?.addRange(range);
  fireEvent.mouseUp(editor);
  expect(screen.queryByRole('button', { name: 'writing.formatting.bold' })).toBeNull();
  await user.click(screen.getByText('writing.formatting.label'));
  await user.click(await screen.findByRole('button', { name: 'writing.formatting.color' }));
  await user.click(screen.getByRole('menuitemradio', { name: 'writing.formatting.colors.blue' }));
  expect(onReplace.mock.lastCall?.[0][0].styles).toEqual([
    { start: 4, end: 7, formatting: { color: '0000FF' } },
  ]);
  await user.click(screen.getByRole('button', { name: 'writing.formatting.bold' }));
  expect(onReplace.mock.lastCall?.[0][0].styles).toEqual([
    { start: 4, end: 7, formatting: { bold: true } },
  ]);
  expect(editor).toHaveFocus();
});
