/**
 * SecuritySettings — MFA-flag gating (renders nothing when disabled), the
 * passkey list (labels, synced badge, accessible action names), the empty
 * state, enrollment success/error, and the destructive revocation flow
 * (confirm dialog → delete → toast, plus the error path).
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import userEvent from '@testing-library/user-event';
import type { PasskeyCredential } from '@/hooks/useWebAuthn';
import apiClient from '@/lib/api-client';

const { useAuthFeatures, usePasskeys, useWebAuthn } = vi.hoisted(() => ({
  useAuthFeatures: vi.fn(),
  usePasskeys: vi.fn(),
  useWebAuthn: vi.fn(),
}));
vi.mock('@/hooks/useWebAuthn', () => ({ useAuthFeatures, usePasskeys, useWebAuthn }));
vi.mock('@/lib/webauthn', () => ({ isWebAuthnSupported: () => true }));
// The dialog has its own test file; here it only needs to exist.
vi.mock('@/components/auth/StepUpDialog', () => ({
  StepUpDialog: ({ open }: { open: boolean }) => (open ? <div>step-up-open</div> : null),
}));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
const { logger } = vi.hoisted(() => ({ logger: { error: vi.fn() } }));
vi.mock('@/lib/logger', () => ({ logger }));

import { SecuritySettings } from '../SecuritySettings';

function passkey(over: Partial<PasskeyCredential> = {}): PasskeyCredential {
  return {
    id: 'pk-1',
    label: 'iPhone',
    device_type: 'multi_device',
    backed_up: true,
    transports: ['internal'],
    created_at: '2026-07-01T10:00:00Z',
    last_used_at: '2026-07-20T08:00:00Z',
    ...over,
  };
}

function passkeysHook(over: Record<string, unknown> = {}) {
  return {
    passkeys: [] as PasskeyCredential[],
    loading: false,
    error: null,
    refetch: vi.fn().mockResolvedValue(undefined),
    renamePasskey: vi.fn().mockResolvedValue(undefined),
    deletePasskey: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  // Keep the real security sub-sections mounted, with hermetic status reads.
  vi.spyOn(apiClient, 'get').mockImplementation(async endpoint => {
    if (endpoint === '/auth/totp/status') {
      return { active: false, confirmed_at: null, backup_codes_remaining: 0 };
    }
    if (endpoint === '/auth/step-up/status') {
      return {
        methods: [],
        password_set: false,
        step_up_valid_until: null,
        password_recovery: 'email_link',
        sign_in_provider: null,
      };
    }
    throw new Error(`Unexpected security request: ${endpoint}`);
  });
  useAuthFeatures.mockReturnValue({
    features: { mfa_enabled: true, federated_signin_enabled: true },
    loading: false,
  });
  usePasskeys.mockReturnValue(passkeysHook());
  useWebAuthn.mockReturnValue({
    registerPasskey: vi.fn().mockResolvedValue(passkey()),
    authenticateWithPasskey: vi.fn(),
  });
});

afterEach(() => vi.restoreAllMocks());

async function renderSettings() {
  let view: ReturnType<typeof renderWithProviders> | undefined;
  await act(async () => {
    view = renderWithProviders(<SecuritySettings />);
  });
  if (!view) throw new Error('Security settings did not render');
  return view;
}

describe('SecuritySettings — gating', () => {
  it('renders nothing when the instance has MFA disabled', async () => {
    useAuthFeatures.mockReturnValue({
      features: { mfa_enabled: false, federated_signin_enabled: true },
      loading: false,
    });
    const { container } = await renderSettings();
    expect(container).toBeEmptyDOMElement();
  });

  it('renders the section title and empty state when enabled with no passkeys', async () => {
    await renderSettings();
    expect(screen.getByText('settings.security.passkeys.title')).toBeInTheDocument();
    expect(screen.getByText('settings.security.passkeys.empty')).toBeInTheDocument();
  });

  it('renders itself as the open settings card the shell deep-links to', async () => {
    const { container } = await renderSettings();

    // The anchor id is the deep-link contract (`?section=security-auth`): the
    // pane polls it to tell an absent section from a slow one.
    expect(container.querySelector('#settings-section-security-auth')).not.toBeNull();
    expect(
      screen.getByRole('heading', { name: 'settings.security.auth.title' })
    ).toBeInTheDocument();
    // Body visible on mount — no disclosure step since ADR-227.
    expect(screen.getByText('settings.security.passkeys.empty')).toBeInTheDocument();
  });
});

describe('SecuritySettings — list', () => {
  it('shows each passkey with label, synced badge and accessible actions', async () => {
    usePasskeys.mockReturnValue(
      passkeysHook({
        passkeys: [passkey(), passkey({ id: 'pk-2', label: null, backed_up: false })],
      })
    );
    await renderSettings();

    expect(screen.getByText('iPhone')).toBeInTheDocument();
    // Unnamed credential falls back to the translated placeholder name.
    expect(screen.getByText('settings.security.passkeys.unnamed')).toBeInTheDocument();
    // Only the synced passkey carries the badge.
    expect(screen.getAllByText('settings.security.passkeys.synced')).toHaveLength(1);
    // Accessible names on both action buttons, per credential.
    expect(
      screen.getAllByRole('button', { name: 'settings.security.passkeys.rename_aria' })
    ).toHaveLength(2);
    expect(
      screen.getAllByRole('button', { name: 'settings.security.passkeys.revoke_aria' })
    ).toHaveLength(2);
  });
});

describe('SecuritySettings — enrollment', () => {
  it('registers a passkey with the typed label and toasts success', async () => {
    const registerPasskey = vi.fn().mockResolvedValue(passkey());
    useWebAuthn.mockReturnValue({ registerPasskey, authenticateWithPasskey: vi.fn() });
    const user = userEvent.setup();
    await renderSettings();

    await user.click(screen.getByRole('button', { name: /settings\.security\.passkeys\.add$/ }));
    await user.type(screen.getByLabelText('settings.security.passkeys.label_input'), 'PC bureau');
    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.add_confirm' })
    );

    await waitFor(() => expect(registerPasskey).toHaveBeenCalledWith('PC bureau'));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.security.passkeys.added')
    );
  });

  it('keeps the pressed button able to take the focus back while the enrollment runs', async () => {
    let release: (value: PasskeyCredential) => void = () => {};
    const registerPasskey = vi.fn(
      () =>
        new Promise<PasskeyCredential>(resolve => {
          release = resolve;
        })
    );
    useWebAuthn.mockReturnValue({ registerPasskey, authenticateWithPasskey: vi.fn() });
    const user = userEvent.setup();
    await renderSettings();
    await user.click(screen.getByRole('button', { name: /settings\.security\.passkeys\.add$/ }));
    const field = screen.getByLabelText('settings.security.passkeys.label_input');
    const confirm = screen.getByRole('button', { name: 'settings.security.passkeys.add_confirm' });

    await user.click(confirm);
    expect(confirm).toHaveAttribute('aria-busy', 'true');
    expect(field).toHaveAttribute('readonly');
    // A step-up dialog opened on the way takes the focus, then hands it back to the button.
    act(() => field.focus());
    act(() => confirm.focus());

    expect(confirm).toHaveFocus();
    expect(confirm).not.toBeDisabled();
    await user.click(confirm);
    expect(registerPasskey).toHaveBeenCalledTimes(1);
    await act(async () => release(passkey()));
    expect(toast.success).toHaveBeenCalledWith('settings.security.passkeys.added');
  });

  it('toasts an error when the ceremony fails and keeps the dialog open', async () => {
    const registerPasskey = vi.fn().mockRejectedValue(new Error('NotAllowedError'));
    useWebAuthn.mockReturnValue({ registerPasskey, authenticateWithPasskey: vi.fn() });
    const user = userEvent.setup();
    await renderSettings();

    await user.click(screen.getByRole('button', { name: /settings\.security\.passkeys\.add$/ }));
    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.add_confirm' })
    );

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.security.passkeys.add_error')
    );
    expect(logger.error).toHaveBeenCalledWith('Passkey enrollment failed', expect.any(Error), {
      component: 'SecuritySettings',
    });
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });
});

describe('SecuritySettings — revocation', () => {
  it('deletes after explicit confirmation and toasts success', async () => {
    const deletePasskey = vi.fn().mockResolvedValue(undefined);
    usePasskeys.mockReturnValue(passkeysHook({ passkeys: [passkey()], deletePasskey }));
    const user = userEvent.setup();
    await renderSettings();

    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.revoke_aria' })
    );
    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.revoke_confirm' })
    );

    await waitFor(() => expect(deletePasskey).toHaveBeenCalledWith('pk-1'));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.security.passkeys.revoked')
    );
  });

  it('keeps a confirmation opened while a revocation runs focusable, refusing, then acting on its own passkey', async () => {
    let release: () => void = () => {};
    const deletePasskey = vi.fn(
      (id: string) =>
        new Promise<void>(resolve => {
          if (id === 'pk-1') release = resolve;
          else resolve();
        })
    );
    usePasskeys.mockReturnValue(
      passkeysHook({
        passkeys: [passkey(), passkey({ id: 'pk-2', label: 'Laptop' })],
        deletePasskey,
      })
    );
    const user = userEvent.setup();
    await renderSettings();
    const [first, second] = screen.getAllByRole('button', {
      name: 'settings.security.passkeys.revoke_aria',
    });
    await user.click(first);
    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.revoke_confirm' })
    );
    expect(deletePasskey).toHaveBeenCalledWith('pk-1');

    // The other passkey is asked about while the first revocation is on its way.
    await user.click(second);
    const dialog = await screen.findByRole('alertdialog');
    const confirm = within(dialog).getByRole('button', {
      name: 'settings.security.passkeys.revoke_confirm',
    });
    const cancel = within(dialog).getByRole('button', { name: 'common.cancel' });
    for (const button of [confirm, cancel]) {
      expect(button).toHaveAttribute('aria-disabled', 'true');
      expect(button).not.toBeDisabled();
    }
    await user.click(confirm);
    await user.click(cancel);
    expect(deletePasskey).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();

    // The first revocation lands: the question about the other passkey stays and acts on it.
    await act(async () => release());
    expect(toast.success).toHaveBeenCalledWith('settings.security.passkeys.revoked');
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
    await user.click(confirm);
    expect(deletePasskey).toHaveBeenLastCalledWith('pk-2');
  });

  /** Revokes the first passkey listed, then re-reads the list without it. */
  async function revokeFirstAndReread(passkeys: PasskeyCredential[]) {
    const deletePasskey = vi.fn().mockResolvedValue(undefined);
    usePasskeys.mockReturnValue(passkeysHook({ passkeys, deletePasskey }));
    const user = userEvent.setup();
    const { rerender } = await renderSettings();
    const [revoked] = screen.getAllByRole('button', {
      name: 'settings.security.passkeys.revoke_aria',
    });
    await user.click(revoked);
    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.revoke_confirm' })
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.security.passkeys.revoked')
    );
    // The closing confirmation gave the focus back to the revoked row's button.
    await waitFor(() => expect(revoked).toHaveFocus());
    usePasskeys.mockReturnValue(passkeysHook({ passkeys: passkeys.slice(1), deletePasskey }));
    rerender(<SecuritySettings />);
    await act(async () => {});
    expect(revoked).not.toBeInTheDocument();
  }

  it('hands the focus to the next passkey when the revoked one leaves', async () => {
    const restore = emulateChromeBlur();
    try {
      await revokeFirstAndReread([passkey(), passkey({ id: 'pk-2', label: 'Laptop' })]);

      expect(
        screen.getByRole('button', { name: 'settings.security.passkeys.revoke_aria' })
      ).toHaveFocus();
    } finally {
      restore();
    }
  });

  it('hands the focus to « Add a passkey » when the last one is revoked', async () => {
    const restore = emulateChromeBlur();
    try {
      await revokeFirstAndReread([passkey()]);

      expect(
        screen.getByRole('button', { name: /settings\.security\.passkeys\.add$/ })
      ).toHaveFocus();
    } finally {
      restore();
    }
  });

  it('toasts an error when revocation fails', async () => {
    const deletePasskey = vi.fn().mockRejectedValue(new Error('500'));
    usePasskeys.mockReturnValue(passkeysHook({ passkeys: [passkey()], deletePasskey }));
    const user = userEvent.setup();
    await renderSettings();

    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.revoke_aria' })
    );
    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.revoke_confirm' })
    );

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.security.passkeys.revoke_error')
    );
    expect(logger.error).toHaveBeenCalledWith('Passkey revocation failed', expect.any(Error), {
      component: 'SecuritySettings',
    });
  });
});

describe('SecuritySettings — rename', () => {
  it('renames through the dialog and toasts success', async () => {
    const renamePasskey = vi.fn().mockResolvedValue(undefined);
    usePasskeys.mockReturnValue(passkeysHook({ passkeys: [passkey()], renamePasskey }));
    const user = userEvent.setup();
    await renderSettings();

    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.rename_aria' })
    );
    const input = screen.getByLabelText('settings.security.passkeys.label_input');
    await user.clear(input);
    await user.type(input, 'Nouveau nom');
    await user.click(screen.getByRole('button', { name: 'common.save' }));

    await waitFor(() => expect(renamePasskey).toHaveBeenCalledWith('pk-1', 'Nouveau nom'));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('settings.security.passkeys.renamed')
    );
  });

  it('keeps the pressed Save able to take the focus back while the rename runs', async () => {
    let release: (value: undefined) => void = () => {};
    const renamePasskey = vi.fn(
      () =>
        new Promise<undefined>(resolve => {
          release = resolve;
        })
    );
    usePasskeys.mockReturnValue(passkeysHook({ passkeys: [passkey()], renamePasskey }));
    const user = userEvent.setup();
    await renderSettings();
    await user.click(
      screen.getByRole('button', { name: 'settings.security.passkeys.rename_aria' })
    );
    const field = screen.getByLabelText('settings.security.passkeys.label_input');
    const save = screen.getByRole('button', { name: 'common.save' });

    await user.click(save);
    expect(save).toHaveAttribute('aria-busy', 'true');
    expect(field).toHaveAttribute('readonly');
    // A step-up dialog opened on the way takes the focus, then hands it back to the button.
    act(() => field.focus());
    act(() => save.focus());

    expect(save).toHaveFocus();
    expect(save).not.toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'common.cancel' }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(renamePasskey).toHaveBeenCalledTimes(1);
    await act(async () => release(undefined));
    expect(toast.success).toHaveBeenCalledWith('settings.security.passkeys.renamed');
  });
});
