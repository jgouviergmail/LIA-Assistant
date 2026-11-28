/**
 * The world's avatar that could not be read: its failure stays said while a Retry reads again,
 * and the Retry says it is on its way, its focus kept (owner rule 2026-11-26).
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { profile } = vi.hoisted(() => ({
  profile: {
    value: {
      avatar: null,
      loading: false,
      refreshing: false,
      failed: true,
      saving: false,
      save: vi.fn(),
      refresh: vi.fn(async () => undefined),
      reload: vi.fn(),
    },
  },
}));

vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock('../useWorldAvatar', () => ({ useWorldAvatar: () => profile.value }));

import { WorldAdmission } from '../WorldAdmission';
import { WorldAvatarPanel } from '../WorldAvatarPanel';

beforeEach(() => {
  profile.value = { ...profile.value, refreshing: false, failed: true };
});

describe.each([
  ['the admission', () => <WorldAdmission lng="en" ownerId="owner" onEnter={vi.fn()} />],
  ['the avatar panel', () => <WorldAvatarPanel lng="en" ownerId="owner" onDone={vi.fn()} />],
])('%s', (_name, screenOf) => {
  it('says its Retry is on its way while the avatar is read again, focus kept', () => {
    const view = render(screenOf());
    const retry = screen.getByRole('button', { name: 'world.retry' });
    retry.focus();
    fireEvent.click(retry);
    expect(profile.value.refresh).toHaveBeenCalled();

    profile.value = { ...profile.value, refreshing: true };
    view.rerender(screenOf());

    expect(screen.getByRole('button', { name: 'world.retry' })).toBe(retry);
    expect(retry).toHaveAttribute('aria-busy', 'true');
    expect(retry).toHaveFocus();
  });
});
