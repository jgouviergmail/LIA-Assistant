import apiClient from '@/lib/api-client';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
/**
 * NotificationSettings — permission gating (not-configured / denied / loading),
 * the registered-devices list and current-device switch state, the destructive
 * per-device removal (confirm → unregister → toast, plus the error path), and
 * enabling via the permission prompt.
 */

import { afterEach, describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor, act } from '@/__tests__/test-utils';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import type { UseFCMTokenReturn, RegisteredToken } from '@/hooks/useFCMToken';

const { useFCMToken } = vi.hoisted(() => ({ useFCMToken: vi.fn() }));
const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/hooks/useFCMToken', () => ({ useFCMToken }));
// The component resolves the "current device" via getDeviceType(); pin it to web.
vi.mock('@/lib/firebase', () => ({ getDeviceType: () => 'web' }));
// Stub the permission dialog to a visible marker driven purely by `open`.
vi.mock('@/components/notifications/NotificationPrompt', () => ({
  NotificationPrompt: ({ open }: { open: boolean }) => (open ? <div>prompt-open</div> : null),
}));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));

import { NotificationSettings } from '../NotificationSettings';

function token(over: Partial<RegisteredToken> = {}): RegisteredToken {
  return {
    id: 'tok1',
    device_type: 'web',
    device_name: 'This Device',
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
    last_used_at: null,
    ...over,
  };
}

function fcm(over: Partial<UseFCMTokenReturn> = {}): UseFCMTokenReturn {
  return {
    token: null,
    permissionStatus: 'granted',
    isSupported: true,
    isConfigured: true,
    isIOSPWA: false,
    isLoading: false,
    error: null,
    registeredTokens: [],
    requestPermission: vi.fn().mockResolvedValue({ status: 'denied' }),
    unregisterToken: vi.fn().mockResolvedValue(undefined),
    refreshTokens: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}

function renderNotifications() {
  return renderWithProviders(<NotificationSettings lng="en" />);
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuth.mockReturnValue({ user: { id: 'one' } });
});

describe('NotificationSettings — gating', () => {
  it('warns and disables the switch when Firebase is not configured', async () => {
    useFCMToken.mockReturnValue(fcm({ isConfigured: false, permissionStatus: 'not-configured' }));
    await act(async () => renderNotifications());
    expect(screen.getByText('settings.notifications.not_configured_admin')).toBeInTheDocument();
    expect(screen.getByRole('switch')).toBeDisabled();
  });

  it('shows the denied help and disables the switch when permission is denied', async () => {
    useFCMToken.mockReturnValue(fcm({ permissionStatus: 'denied' }));
    await act(async () => renderNotifications());
    expect(screen.getByText('settings.notifications.permission_denied_help')).toBeInTheDocument();
    expect(screen.getByRole('switch')).toBeDisabled();
  });

  it('shows a spinner while the token list loads, the switch busy but never disabled', async () => {
    useFCMToken.mockReturnValue(fcm({ isLoading: true }));
    await act(async () => renderNotifications());
    expect(screen.getByRole('status')).toBeInTheDocument();
    // A load is a wait, not an impossibility: the switch keeps the keyboard focus.
    const toggle = screen.getByRole('switch');
    expect(toggle).toHaveAttribute('aria-busy', 'true');
    expect(toggle).not.toBeDisabled();
  });
});

describe('NotificationSettings — devices', () => {
  it('lists the registered device and checks the switch for the current device', async () => {
    useFCMToken.mockReturnValue(fcm({ registeredTokens: [token()] }));
    await act(async () => renderNotifications());
    expect(screen.getByText('settings.notifications.registered_devices')).toBeInTheDocument();
    expect(screen.getByText('This Device')).toBeInTheDocument();
    expect(screen.getByRole('switch')).toBeChecked();
  });

  it('shows the empty state when granted with no registered device', async () => {
    useFCMToken.mockReturnValue(fcm({ registeredTokens: [] }));
    await act(async () => renderNotifications());
    expect(screen.getByText('settings.notifications.no_devices')).toBeInTheDocument();
  });

  it('removes a device after confirmation and toasts success', async () => {
    const unregisterToken = vi.fn().mockResolvedValue(undefined);
    useFCMToken.mockReturnValue(fcm({ registeredTokens: [token()], unregisterToken }));
    const { user } = await act(async () => renderNotifications());
    await user.click(
      screen.getByRole('button', { name: 'settings.notifications.remove_device_title' })
    );
    await user.click(await screen.findByRole('button', { name: 'common.delete' }));
    await waitFor(() => expect(unregisterToken).toHaveBeenCalledWith('tok1'));
    expect(toast.success).toHaveBeenCalledTimes(1);
  });

  it('hands the focus back to the trigger of the device being removed: busy, never disabled', async () => {
    const unregisterToken = vi.fn(() => new Promise<void>(() => {}));
    useFCMToken.mockReturnValue(fcm({ registeredTokens: [token()], unregisterToken }));
    const { user } = await act(async () => renderNotifications());
    const trigger = screen.getByRole('button', {
      name: 'settings.notifications.remove_device_title',
    });
    await user.click(trigger);

    await user.click(await screen.findByRole('button', { name: 'common.delete' }));

    expect(unregisterToken).toHaveBeenCalledWith('tok1');
    // The closing confirmation gives the focus back to its trigger, which must still take it.
    await waitFor(() => expect(trigger).toHaveFocus());
    expect(trigger).toHaveAttribute('aria-busy', 'true');
    expect(trigger).not.toBeDisabled();
    // Busy, the trigger opens no second confirmation for the same device.
    await user.click(trigger);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  /** Removes the first device listed, then re-reads the list without it. */
  async function removeFirstAndReread(tokens: RegisteredToken[]) {
    const unregisterToken = vi.fn().mockResolvedValue(undefined);
    useFCMToken.mockReturnValue(fcm({ registeredTokens: tokens, unregisterToken }));
    const { user, rerender } = await act(async () => renderNotifications());
    const [removed] = screen.getAllByRole('button', {
      name: 'settings.notifications.remove_device_title',
    });
    await user.click(removed);
    await user.click(await screen.findByRole('button', { name: 'common.delete' }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1));
    // The closing confirmation gave the focus back to the removed device's trigger.
    await waitFor(() => expect(removed).toHaveFocus());
    useFCMToken.mockReturnValue(fcm({ registeredTokens: tokens.slice(1), unregisterToken }));
    rerender(<NotificationSettings lng="en" />);
    await act(async () => {});
    expect(removed).not.toBeInTheDocument();
  }

  it('hands the focus to the next device when the removed one leaves', async () => {
    const restore = emulateChromeBlur();
    try {
      await removeFirstAndReread([
        token(),
        token({ id: 'tok2', device_type: 'android', device_name: 'Phone' }),
      ]);

      expect(
        screen.getByRole('button', { name: 'settings.notifications.remove_device_title' })
      ).toHaveFocus();
    } finally {
      restore();
    }
  });

  it('hands the focus to the section switch when the last device is removed', async () => {
    const restore = emulateChromeBlur();
    try {
      await removeFirstAndReread([token()]);

      expect(screen.getByRole('switch')).toHaveFocus();
    } finally {
      restore();
    }
  });

  it('toasts an error when device removal fails', async () => {
    const unregisterToken = vi.fn().mockRejectedValue(new Error('boom'));
    useFCMToken.mockReturnValue(fcm({ registeredTokens: [token()], unregisterToken }));
    const { user } = await act(async () => renderNotifications());
    await user.click(
      screen.getByRole('button', { name: 'settings.notifications.remove_device_title' })
    );
    await user.click(await screen.findByRole('button', { name: 'common.delete' }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
  });
});

describe('NotificationSettings — enabling', () => {
  it('opens the permission prompt when enabling from an ungranted state', async () => {
    useFCMToken.mockReturnValue(fcm({ permissionStatus: 'default', registeredTokens: [] }));
    const { user } = await act(async () => renderNotifications());
    expect(screen.queryByText('prompt-open')).not.toBeInTheDocument();
    await user.click(screen.getByRole('switch'));
    expect(screen.getByText('prompt-open')).toBeInTheDocument();
  });
});

it('does not toast a completed removal into a different account', async () => {
  let finish: () => void = () => {};
  const unregisterToken = vi.fn(
    () =>
      new Promise<void>(done => {
        finish = done;
      })
  );
  useFCMToken.mockReturnValue(fcm({ registeredTokens: [token()], unregisterToken }));
  const view = await act(async () => renderNotifications());
  await view.user.click(
    screen.getByRole('button', { name: 'settings.notifications.remove_device_title' })
  );
  await view.user.click(await screen.findByRole('button', { name: 'common.delete' }));
  await waitFor(() => expect(unregisterToken).toHaveBeenCalledOnce());
  useAuth.mockReturnValue({ user: { id: 'two' } });
  view.rerender(<NotificationSettings lng="en" />);
  await act(async () => {
    finish();
  });
  expect(toast.success).not.toHaveBeenCalled();
  expect(toast.error).not.toHaveBeenCalled();
});

beforeEach(() => {
  vi.spyOn(apiClient, 'get').mockResolvedValue(appConfigFixture());
});
afterEach(() => vi.restoreAllMocks());
