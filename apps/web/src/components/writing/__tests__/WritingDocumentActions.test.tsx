/**
 * A document's acts in the edit view: on a phone « Duplicate » and « Archive » are entries of
 * « Manage », beside which the deletion stands alone; from `sm` they stay buttons (owner request
 * 2026-11-25). jsdom draws no sheet: the sheet's switch is read from the classes each carries.
 */
import { beforeEach, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, within } from '@/__tests__/test-utils';
import type { WritingDocument } from '@/types/writing';

vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});
import en from '../../../../locales/en/translation.json';
import { WritingDocumentActions } from '../WritingDocumentActions';

const doc: WritingDocument = {
  id: 'doc',
  title: 'Notes',
  format: 'md',
  revision: 3,
  created_at: '2026-11-23T10:00:00Z',
  updated_at: '2026-11-23T11:00:00Z',
  archived: false,
  has_original: false,
};
const onAction = vi.fn();
const onCopy = vi.fn();

function drawn(held = false) {
  return renderWithProviders(
    <WritingDocumentActions
      lng="en"
      doc={doc}
      layout="detail"
      held={held}
      canCopy={false}
      knowledge={false}
      canDuplicate
      onCopy={onCopy}
      onAction={onAction}
    />
  );
}

beforeEach(() => vi.clearAllMocks());

it('offers duplicate and archive inside « Manage » for a phone, the deletion beside it', async () => {
  const user = userEvent.setup();
  drawn();

  // Beside « Manage »: the deletion at every width, the two others from `sm` only.
  expect(screen.getByRole('button', { name: en.common.delete })).not.toHaveClass('hidden');
  for (const name of [en.writing.duplicate, en.writing.archive])
    expect(screen.getByRole('button', { name })).toHaveClass('hidden', 'sm:inline-flex');

  await user.click(screen.getByRole('button', { name: en.writing.manage }));
  const menu = await screen.findByRole('menu');
  const duplicate = within(menu).getByRole('menuitem', { name: en.writing.duplicate });
  const archive = within(menu).getByRole('menuitem', { name: en.writing.archive });
  // The menu's own entries stand down where the buttons stand.
  expect(duplicate).toHaveClass('sm:hidden');
  expect(archive).toHaveClass('sm:hidden');
  expect(within(menu).queryByRole('menuitem', { name: en.common.delete })).toBeNull();

  await user.click(duplicate);
  expect(onAction).toHaveBeenCalledExactlyOnceWith('duplicate');
});

it('keeps those entries out of reach while the document is held', async () => {
  const user = userEvent.setup();
  drawn(true);

  await user.click(screen.getByRole('button', { name: en.writing.manage }));
  const menu = await screen.findByRole('menu');
  expect(within(menu).getByRole('menuitem', { name: en.writing.archive })).toHaveAttribute(
    'aria-disabled',
    'true'
  );
});
