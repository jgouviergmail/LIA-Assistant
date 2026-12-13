/**
 * UsagePreferencesSettings — the exchange rhythm (ADR-311).
 *
 * A native radio group showing the EFFECTIVE rhythm the API publishes (the
 * person's choice, else the instance default), a choice persisted through the
 * generic profile update then refreshed and toasted, the no-op re-selection,
 * the error toast, and the group busy (never disabled) while a choice is being saved.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { makeUser } from '@/__tests__/factories';
import type { User } from '@/lib/auth';

const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
const { patch } = vi.hoisted(() => ({ patch: vi.fn() }));
vi.mock('@/lib/api-client', () => ({ default: { patch } }));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));

import { UsagePreferencesSettings } from '../UsagePreferencesSettings';

const PREFIX = 'settings.usage_preferences.exchange_rhythm';
const OPTION = (rhythm: string) => `${PREFIX}.options.${rhythm}.label`;

function authed(over: Partial<User> = {}) {
  return {
    user: makeUser({ id: 'u1', exchange_rhythm: 'occasional', ...over }),
    refreshUser: vi.fn(),
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  patch.mockResolvedValue({});
});

describe('UsagePreferencesSettings', () => {
  it('offers the two rhythms as one native radio group, the effective one checked', () => {
    useAuth.mockReturnValue(authed({ exchange_rhythm: 'frequent' }));
    renderWithProviders(<UsagePreferencesSettings lng="en" />);

    const group = screen.getByRole('group', { name: `${PREFIX}.legend` });
    expect(within(group).getAllByRole('radio')).toHaveLength(2);
    expect(screen.getByRole('radio', { name: OPTION('frequent') })).toBeChecked();
    expect(screen.getByRole('radio', { name: OPTION('occasional') })).not.toBeChecked();
  });

  it('describes each option with its own sentence', () => {
    useAuth.mockReturnValue(authed());
    renderWithProviders(<UsagePreferencesSettings lng="en" />);

    for (const rhythm of ['frequent', 'occasional']) {
      expect(screen.getByRole('radio', { name: OPTION(rhythm) })).toHaveAccessibleDescription(
        `${PREFIX}.options.${rhythm}.description`
      );
    }
  });

  it('choosing the other rhythm persists it on the profile, refreshes and toasts', async () => {
    const ctx = authed({ exchange_rhythm: 'occasional' });
    useAuth.mockReturnValue(ctx);
    const { user } = renderWithProviders(<UsagePreferencesSettings lng="en" />);

    await user.click(screen.getByRole('radio', { name: OPTION('frequent') }));

    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith('/users/u1', { exchange_rhythm: 'frequent' })
    );
    expect(ctx.refreshUser).toHaveBeenCalled();
    expect(toast.success).toHaveBeenCalledWith(`${PREFIX}.options.frequent.selected`);
  });

  it('re-choosing the current rhythm sends nothing', async () => {
    useAuth.mockReturnValue(authed({ exchange_rhythm: 'occasional' }));
    const { user } = renderWithProviders(<UsagePreferencesSettings lng="en" />);

    await user.click(screen.getByRole('radio', { name: OPTION('occasional') }));

    expect(patch).not.toHaveBeenCalled();
  });

  it('a failed update shows the error toast', async () => {
    patch.mockRejectedValue(new Error('boom'));
    useAuth.mockReturnValue(authed({ exchange_rhythm: 'occasional' }));
    const { user } = renderWithProviders(<UsagePreferencesSettings lng="en" />);

    await user.click(screen.getByRole('radio', { name: OPTION('frequent') }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
    expect(toast.success).not.toHaveBeenCalled();
  });

  it('keeps the chosen radio focused while its choice is saved: busy, never disabled', async () => {
    let release: () => void = () => {};
    patch.mockReturnValue(new Promise<void>(resolve => (release = resolve)));
    useAuth.mockReturnValue(authed({ exchange_rhythm: 'occasional' }));
    const { user } = renderWithProviders(<UsagePreferencesSettings lng="en" />);
    const group = screen.getByRole('group', { name: `${PREFIX}.legend` });
    const frequent = screen.getByRole('radio', { name: OPTION('frequent') });

    await user.click(frequent);

    await waitFor(() => expect(group).toHaveAttribute('aria-busy', 'true'));
    // Disabling the group would throw the radio holding the focus back to <body>.
    expect(group).not.toBeDisabled();
    expect(frequent).not.toBeDisabled();
    expect(frequent).toHaveAttribute('aria-disabled', 'true');
    expect(frequent).toHaveFocus();
    // The guard, not an attribute, refuses another choice meanwhile.
    await user.click(frequent);
    expect(patch).toHaveBeenCalledTimes(1);

    release();
    await waitFor(() => expect(group).not.toHaveAttribute('aria-busy'));
    expect(frequent).not.toHaveAttribute('aria-disabled');
  });

  it('withdraws frequent exchanges when the ReAct model cannot take every tool, and says why', async () => {
    // ADR-404: the API publishes the capacity; the effective rhythm is then occasional.
    useAuth.mockReturnValue(
      authed({ exchange_rhythm: 'occasional', frequent_exchanges_available: false })
    );
    const { user } = renderWithProviders(<UsagePreferencesSettings lng="en" />);
    const frequent = screen.getByRole('radio', { name: OPTION('frequent') });

    expect(frequent).toBeDisabled();
    expect(frequent).toHaveAccessibleDescription(
      `${PREFIX}.options.frequent.description ${PREFIX}.options.frequent.unavailable`
    );
    expect(screen.getByRole('radio', { name: OPTION('occasional') })).toBeChecked();
    expect(screen.getByRole('radio', { name: OPTION('occasional') })).toBeEnabled();

    await user.click(frequent);
    expect(patch).not.toHaveBeenCalled();
  });

  it('offers both rhythms when the API says nothing of the capacity', () => {
    useAuth.mockReturnValue(authed({ exchange_rhythm: 'occasional' }));
    renderWithProviders(<UsagePreferencesSettings lng="en" />);

    expect(screen.getByRole('radio', { name: OPTION('frequent') })).toBeEnabled();
    expect(screen.queryByText(`${PREFIX}.options.frequent.unavailable`)).not.toBeInTheDocument();
  });

  it('stays disabled without an account: there is nothing to choose for', () => {
    useAuth.mockReturnValue({ user: null, refreshUser: vi.fn() });
    renderWithProviders(<UsagePreferencesSettings lng="en" />);

    expect(screen.getByRole('group', { name: `${PREFIX}.legend` })).toBeDisabled();
  });
});
