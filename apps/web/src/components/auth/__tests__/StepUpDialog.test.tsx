/**
 * StepUpDialog — offers the account's available methods (fetched from the
 * status endpoint), verifies with password/TOTP, reports success to the
 * guard, and surfaces failures inline without closing.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import userEvent from '@testing-library/user-event';

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, get, post } };
});
vi.mock('@/lib/webauthn', () => ({
  isWebAuthnSupported: () => true,
  parseRequestOptions: vi.fn(),
  serializeAuthenticationCredential: vi.fn(),
}));
const { initiateGoogleOAuth } = vi.hoisted(() => ({ initiateGoogleOAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ initiateGoogleOAuth }),
}));
const { shell } = vi.hoisted(() => ({ shell: { native: false } }));
vi.mock('@/lib/native/shell', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/native/shell')>()),
  isNativeShell: () => shell.native,
}));

import { StepUpDialog } from '../StepUpDialog';

beforeEach(() => {
  vi.clearAllMocks();
  shell.native = false;
  get.mockResolvedValue({
    methods: ['password', 'totp', 'passkey'],
    password_set: true,
    step_up_valid_until: null,
  });
});

describe('StepUpDialog', () => {
  it('renders the methods reported by the status endpoint', async () => {
    renderWithProviders(<StepUpDialog open onVerified={vi.fn()} onCancel={vi.fn()} />);

    expect(await screen.findByLabelText('auth.stepUp.password_label')).toBeInTheDocument();
    expect(screen.getByLabelText('auth.stepUp.totp_label')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'auth.stepUp.passkey_button' })).toBeInTheDocument();
  });

  it('verifies with the password and reports success', async () => {
    post.mockResolvedValue({});
    const onVerified = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<StepUpDialog open onVerified={onVerified} onCancel={vi.fn()} />);

    await user.type(await screen.findByLabelText('auth.stepUp.password_label'), 'pw');
    await user.click(screen.getByRole('button', { name: 'auth.stepUp.password_submit' }));

    await waitFor(() =>
      expect(post).toHaveBeenCalledWith('/auth/step-up/password', { password: 'pw' })
    );
    await waitFor(() => expect(onVerified).toHaveBeenCalled());
  });

  it('keeps the focus on the method being verified while the others wait', async () => {
    let answer: (value: unknown) => void = () => {};
    post.mockImplementation(() => new Promise(resolve => (answer = resolve)));
    const onVerified = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<StepUpDialog open onVerified={onVerified} onCancel={vi.fn()} />);

    await user.type(await screen.findByLabelText('auth.stepUp.password_label'), 'pw');
    const submit = screen.getByRole('button', { name: 'auth.stepUp.password_submit' });
    await user.click(submit);

    // Busy, never disabled: the button pressed keeps the keyboard.
    expect(submit).toHaveFocus();
    expect(submit).not.toBeDisabled();
    expect(submit).toHaveAttribute('aria-busy', 'true');
    // Another method waits, focusable and refusing; Cancel, which holds no focus, is disabled.
    const passkey = screen.getByRole('button', { name: 'auth.stepUp.passkey_button' });
    expect(passkey).toHaveAttribute('aria-disabled', 'true');
    expect(passkey).not.toHaveAttribute('aria-busy');
    expect(passkey).not.toBeDisabled();
    expect(screen.getByRole('button', { name: 'common.cancel' })).toBeDisabled();
    await user.click(submit);
    await user.click(passkey);
    expect(post).toHaveBeenCalledTimes(1);

    answer({});
    await waitFor(() => expect(onVerified).toHaveBeenCalled());
  });

  it('keeps the dialog open with an inline error on failure', async () => {
    post.mockRejectedValue(new Error('401'));
    const onVerified = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<StepUpDialog open onVerified={onVerified} onCancel={vi.fn()} />);

    await user.type(await screen.findByLabelText('auth.stepUp.password_label'), 'bad');
    await user.click(screen.getByRole('button', { name: 'auth.stepUp.password_submit' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('auth.stepUp.error');
    expect(onVerified).not.toHaveBeenCalled();
  });

  it('hides method inputs the account does not support', async () => {
    get.mockResolvedValue({
      methods: ['password'],
      password_set: true,
      step_up_valid_until: null,
    });
    renderWithProviders(<StepUpDialog open onVerified={vi.fn()} onCancel={vi.fn()} />);

    expect(await screen.findByLabelText('auth.stepUp.password_label')).toBeInTheDocument();
    expect(screen.queryByLabelText('auth.stepUp.totp_label')).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'auth.stepUp.passkey_button' })
    ).not.toBeInTheDocument();
  });

  it('offers a Google re-sign-in to an OAuth-only account (anti-deadlock)', async () => {
    get.mockResolvedValue({
      methods: ['oauth_google'],
      password_set: false,
      step_up_valid_until: null,
    });
    const user = userEvent.setup();
    renderWithProviders(<StepUpDialog open onVerified={vi.fn()} onCancel={vi.fn()} />);

    const googleButton = await screen.findByRole('button', {
      name: 'auth.stepUp.oauth_google_button',
    });
    expect(screen.getByText('auth.stepUp.oauth_hint')).toBeInTheDocument();
    expect(screen.queryByLabelText('auth.stepUp.password_label')).not.toBeInTheDocument();

    await user.click(googleButton);
    await waitFor(() => expect(initiateGoogleOAuth).toHaveBeenCalled());
  });

  it('gives the dialog back in a native shell, which keeps the page', async () => {
    shell.native = true;
    initiateGoogleOAuth.mockResolvedValue(undefined);
    get.mockResolvedValue({
      methods: ['oauth_google'],
      password_set: false,
      step_up_valid_until: null,
    });
    const onCancel = vi.fn();
    const user = userEvent.setup();
    renderWithProviders(<StepUpDialog open onVerified={vi.fn()} onCancel={onCancel} />);

    const googleButton = await screen.findByRole('button', {
      name: 'auth.stepUp.oauth_google_button',
    });
    await user.click(googleButton);

    // The system browser has the address: nothing is on its way here any more.
    await waitFor(() => expect(googleButton).not.toHaveAttribute('aria-busy'));
    const cancel = screen.getByRole('button', { name: 'common.cancel' });
    expect(cancel).not.toBeDisabled();
    await user.click(cancel);
    expect(onCancel).toHaveBeenCalledOnce();
  });

  it('keeps the password field focusable, read-only, while it is verified', async () => {
    let answer: (value: unknown) => void = () => undefined;
    post.mockImplementation(
      () =>
        new Promise(resolve => {
          answer = resolve;
        })
    );
    const user = userEvent.setup();
    renderWithProviders(<StepUpDialog open onVerified={vi.fn()} onCancel={vi.fn()} />);
    const field = await screen.findByLabelText('auth.stepUp.password_label');
    await user.type(field, 'secret');
    await user.click(screen.getByRole('button', { name: 'auth.stepUp.password_submit' }));

    expect(field).not.toBeDisabled();
    expect(field).toHaveAttribute('readonly');
    answer({});
  });

  it('explains itself instead of a bare Cancel when no method exists', async () => {
    get.mockResolvedValue({
      methods: [],
      password_set: false,
      step_up_valid_until: null,
    });
    renderWithProviders(<StepUpDialog open onVerified={vi.fn()} onCancel={vi.fn()} />);

    expect(await screen.findByText('auth.stepUp.no_methods')).toBeInTheDocument();
  });
});
