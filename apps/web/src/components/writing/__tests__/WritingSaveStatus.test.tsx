/**
 * The save status of a document, and its Retry where trying again can succeed.
 *
 * A save under way ends a failure, yet the Retry pressed stays, busy and holding the keyboard,
 * until the save it started lands or fails again (ADR-206 amendment 2026-11-26): removed under
 * the press, it handed the keyboard on before anything was answered.
 */
import type { ComponentProps } from 'react';
import { afterEach, expect, it, vi } from 'vitest';

import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { act, renderWithProviders, screen } from '@/__tests__/test-utils';
import type { WritingDraft } from '@/hooks/useWritingDraft';
import type { WritingSnapshot } from '@/types/writing';
import { WritingSaveStatus } from '../WritingSaveStatus';

type Props = ComponentProps<typeof WritingSaveStatus>;

const snapshot: WritingSnapshot = {
  document: {
    id: '0a023551-fa03-4cd8-ba25-53bed38500a8',
    title: 'Notes',
    format: 'md',
    revision: 1,
    created_at: '2026-11-27T08:00:00Z',
    updated_at: '2026-11-27T08:00:00Z',
    archived: false,
    has_original: false,
  },
  text: 'Draft',
};

function draft(overrides: Partial<WritingDraft> = {}): WritingDraft {
  return {
    base: snapshot,
    text: snapshot.text,
    setText: vi.fn(),
    blocks: [],
    setBlocks: vi.fn(),
    phrases: [],
    setPhrases: vi.fn(),
    title: snapshot.document.title,
    setTitle: vi.fn(),
    dirty: false,
    status: 'saved',
    save: async () => snapshot,
    adopt: vi.fn(),
    ...overrides,
  };
}

function props(overrides: Partial<Props> = {}): Props {
  return {
    lng: 'en',
    draft: draft(),
    canEdit: true,
    onReadRemote: vi.fn(),
    onAdoptRemote: vi.fn(),
    ...overrides,
  };
}

let restore: () => void = () => {};
afterEach(() => restore());

it('keeps the Retry pressed, busy under the keyboard, through the save it started', async () => {
  const refused = Promise.withResolvers<WritingSnapshot | undefined>();
  const save = vi.fn<WritingDraft['save']>().mockReturnValueOnce(refused.promise);
  const at = (status: WritingDraft['status']) => (
    <WritingSaveStatus {...props({ draft: draft({ status, save }) })} />
  );
  const { user, rerender } = renderWithProviders(at('error'));
  const retry = screen.getByRole('button', { name: 'writing.retry' });

  // Chrome blurs a focused node React removes: a Retry gone under the press would show it.
  restore = emulateChromeBlur();
  await user.click(retry);
  expect(save).toHaveBeenCalledOnce();
  // The draft says its save is on its way, which ends the failure.
  rerender(at('saving'));
  expect(retry).toBeInTheDocument();
  expect(retry).toHaveAttribute('aria-busy', 'true');
  expect(retry).toHaveFocus();

  // Refused again: the Retry is ready, the keyboard still on it.
  rerender(at('error'));
  await act(async () => refused.resolve(undefined));
  expect(retry).not.toHaveAttribute('aria-busy');
  expect(retry).toHaveFocus();

  // Tried again, the save lands: the Retry leaves with the failure.
  const landed = Promise.withResolvers<WritingSnapshot | undefined>();
  save.mockReturnValueOnce(landed.promise);
  await user.click(retry);
  rerender(at('saving'));
  expect(retry).toHaveAttribute('aria-busy', 'true');
  rerender(at('saved'));
  await act(async () => landed.resolve(snapshot));
  expect(screen.queryByRole('button', { name: 'writing.retry' })).toBeNull();
  expect(screen.getByRole('status')).toHaveTextContent('writing.status.saved');
});
