import { useCallback, useRef } from 'react';
import { expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent } from '@/__tests__/test-utils';
import type { WritingSelection, WritingSnapshot } from '@/types/writing';

vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});
vi.mock('@/hooks/useWriting', () => ({ WRITING_API: '/writing', useWritingSave: () => vi.fn() }));
vi.mock('@/hooks/useApplicationAccountLifetime', () => ({
  useApplicationAccountLifetime: () => ({ isCurrent: () => true }),
}));
import { useWritingDraft } from '@/hooks/useWritingDraft';
import { useWritingSelection } from '@/hooks/useWritingSelection';
import { WritingEditorContent } from '../WritingEditorContent';

const notes: WritingSnapshot = {
  document: {
    id: 'notes',
    title: 'Notes',
    format: 'md',
    revision: 1,
    created_at: '2026-12-04T10:00:00Z',
    updated_at: '2026-12-04T10:00:00Z',
    archived: false,
    has_original: false,
  },
  text: 'First line',
};

/** The workspace around the field, reduced to what a keystroke renders and reports. */
function Workspace({
  told,
  rendered,
}: {
  told: (value: WritingSelection | null) => void;
  rendered: () => void;
}) {
  rendered();
  const draft = useWritingDraft('owner', notes, true);
  const editor = useRef<HTMLTextAreaElement>(null);
  const { selection, select: keep } = useWritingSelection();
  const select = useCallback(
    (value: WritingSelection | null) => {
      told(value);
      keep(value);
    },
    [told, keep]
  );
  return (
    <WritingEditorContent
      lng="en"
      saveStatus={null}
      draft={draft}
      editor={editor}
      readOnly={false}
      selection={selection}
      onSelect={select}
    />
  );
}

it('tells the words and the caret of a keystroke in one render, never losing the selection', async () => {
  const told = vi.fn<(value: WritingSelection | null) => void>();
  let renders = 0;
  renderWithProviders(<Workspace told={told} rendered={() => renders++} />);
  const field = screen.getByRole('textbox', { name: 'Content' });
  await userEvent.click(field);
  await userEvent.keyboard('{End}');
  const before = renders;
  told.mockClear();

  await userEvent.keyboard('!');

  expect(field).toHaveValue('First line!');
  // One render for the keystroke: the words and the caret moved together.
  expect(renders).toBe(before + 1);
  // The caret is told where it now stands, never as « nothing selected ».
  expect(told).not.toHaveBeenCalledWith(null);
  expect(told.mock.calls[0]?.[0]).toMatchObject({ start: 11, end: 11 });
});
