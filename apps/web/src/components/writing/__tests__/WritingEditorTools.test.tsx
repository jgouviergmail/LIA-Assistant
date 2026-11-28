import { useState } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';
import { fireEvent, renderWithProviders, screen, userEvent } from '@/__tests__/test-utils';
import { WritingEditorLayout } from '../WritingEditorLayout';
import { WordParagraphs } from '../WordParagraphs';

const media = vi.hoisted(() => ({ desktop: false }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => media.desktop }));
beforeEach(() => {
  media.desktop = false;
});

function AssistantDraft() {
  const [value, setValue] = useState('');
  return <textarea aria-label="Request" value={value} onChange={e => setValue(e.target.value)} />;
}

function Workspace({ onReplace = vi.fn() }: { onReplace?: () => void }) {
  return (
    <WritingEditorLayout
      lng="en"
      document={
        <WordParagraphs
          lng="en"
          contentHeader={null}
          blocks={[{ id: 0, text: 'One two three', editable: true, heading: null }]}
          readOnly={false}
          onReplace={onReplace}
          onSelect={vi.fn()}
        />
      }
      review={<AssistantDraft />}
    />
  );
}

it('retains the assistant draft when its mobile panel closes and when the viewport becomes desktop', async () => {
  const user = userEvent.setup();
  const view = renderWithProviders(<Workspace />);
  await user.click(screen.getByRole('button', { name: 'writing.dock.lia' }));
  await user.type(screen.getByRole('textbox', { name: 'Request' }), 'Keep this request');
  await user.click(screen.getByRole('button', { name: 'common.close' }));
  expect(screen.queryByRole('textbox', { name: 'Request' })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'writing.dock.lia' }));
  expect(screen.getByRole('textbox', { name: 'Request' })).toHaveValue('Keep this request');
  media.desktop = true;
  view.rerender(<Workspace />);
  expect(screen.getAllByRole('textbox', { name: 'Request' })).toHaveLength(1);
  expect(screen.getByRole('textbox', { name: 'Request' })).toHaveValue('Keep this request');
});

it('keeps the formatting tools unfolded beside the document when its editor is replaced', async () => {
  media.desktop = true;
  const user = userEvent.setup();
  // An insertion rebuilds a Word document: a new editor mounts under the same tools.
  const editor = (generation: number) => (
    <WritingEditorLayout
      lng="en"
      document={
        <WordParagraphs
          key={generation}
          lng="en"
          contentHeader={null}
          blocks={[{ id: 0, text: 'One two three', editable: true, heading: null }]}
          readOnly={false}
          onReplace={vi.fn()}
          onSelect={vi.fn()}
        />
      }
      review={<AssistantDraft />}
    />
  );
  const view = renderWithProviders(editor(1));
  const bold = () => screen.queryByRole('button', { name: 'writing.formatting.bold' });
  expect(bold()).not.toBeInTheDocument();

  await user.click(screen.getByText('writing.formatting.label'));
  expect(bold()).toBeVisible();
  view.rerender(editor(2));
  expect(bold()).toBeVisible();

  // Folded by the person, it stays folded for the next editor too.
  await user.click(screen.getByText('writing.formatting.label'));
  expect(bold()).not.toBeInTheDocument();
  view.rerender(editor(3));
  expect(bold()).not.toBeInTheDocument();
});

it('keeps the selected interval when the mobile format panel takes focus', async () => {
  const user = userEvent.setup();
  const onReplace = vi.fn();
  renderWithProviders(<Workspace onReplace={onReplace} />);
  const field = screen.getByRole('textbox', { name: 'writing.content' });
  field.focus();
  const text = screen.getByText('One two three').firstChild!;
  const range = document.createRange();
  range.setStart(text, 4);
  range.setEnd(text, 7);
  document.getSelection()?.removeAllRanges();
  document.getSelection()?.addRange(range);
  fireEvent.mouseUp(field);
  await user.click(screen.getByRole('button', { name: 'writing.dock.format' }));
  await user.click(screen.getByRole('button', { name: 'writing.formatting.bold' }));
  expect(onReplace).toHaveBeenLastCalledWith([
    expect.objectContaining({
      text: 'One two three',
      styles: [
        expect.objectContaining({
          start: 4,
          end: 7,
          formatting: expect.objectContaining({ bold: true }),
        }),
      ],
    }),
  ]);
  expect(field).toHaveFocus();
});

it('keeps a mobile panel open during reselection and applies formatting to the new interval', async () => {
  const user = userEvent.setup();
  const onReplace = vi.fn();
  renderWithProviders(<Workspace onReplace={onReplace} />);
  const field = screen.getByRole('textbox', { name: 'writing.content' });
  await user.click(screen.getByRole('button', { name: 'writing.dock.format' }));
  fireEvent.pointerDown(field);
  field.focus();
  const text = screen.getByText('One two three').firstChild!;
  const range = document.createRange();
  range.setStart(text, 8);
  range.setEnd(text, 13);
  document.getSelection()?.removeAllRanges();
  document.getSelection()?.addRange(range);
  fireEvent.mouseUp(field);
  expect(screen.getByRole('dialog', { name: 'writing.dock.format' })).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'writing.formatting.bold' }));
  expect(onReplace).toHaveBeenLastCalledWith([
    expect.objectContaining({
      styles: [
        expect.objectContaining({
          start: 8,
          end: 13,
          formatting: expect.objectContaining({ bold: true }),
        }),
      ],
    }),
  ]);
  field.focus();
  await user.keyboard('{Escape}');
  expect(screen.queryByRole('dialog', { name: 'writing.dock.format' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'writing.dock.format' })).toHaveFocus();
});
