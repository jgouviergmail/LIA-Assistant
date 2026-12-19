/**
 * The person's own phone number, declared and verified (phone as a channel).
 *
 * The global i18n stub echoes keys, so every accessible name below IS the key.
 *
 * What the section must guarantee: it exists only when the feature does; the
 * number is shown whole and editable; a refusal is shown as the backend's own
 * sentence next to the field; verification is a two-step (a call, then a
 * code) whose second step appears only while a code is pending; the context
 * switch is a real switch with a translated accessible name.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'phone-owner' } }) }));

import {
  act,
  fireEvent,
  renderWithProviders,
  screen,
  userEvent,
  waitFor,
} from '@/__tests__/test-utils';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import type { TelephonyIdentity } from '@/types/telephony';

const { useTelephonyIdentity, operator } = vi.hoisted(() => ({
  useTelephonyIdentity: vi.fn(),
  operator: { offered: true },
}));

vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { telephony_enabled: true },
      capabilities: { telephony: { enabled: operator.offered, family: 'media' } },
    },
  }),
}));

vi.mock('@/hooks/useTelephonyIdentity', async importOriginal => {
  const actual = await importOriginal<typeof import('@/hooks/useTelephonyIdentity')>();
  return { ...actual, useTelephonyIdentity };
});

import TelephonyIdentitySection from '../TelephonyIdentitySection';

function identity(overrides: Partial<TelephonyIdentity> = {}): TelephonyIdentity {
  return {
    phone_number: '+33612345678',
    verified: false,
    verified_at: null,
    rich_context_enabled: true,
    disabled_domains: [],
    available_domains: ['email', 'event', 'context'],
    verification_pending: false,
    call_mode: 'delegated',
    call_mode_effective: 'delegated',
    live_available: true,
    live_unavailable_reason: null,
    ...overrides,
  };
}

/** A Live direct identity: the rich-context switch is drawn under it alone. */
function direct(overrides: Partial<TelephonyIdentity> = {}): TelephonyIdentity {
  return identity({ call_mode: 'direct', call_mode_effective: 'direct', ...overrides });
}

function mockHook(value: TelephonyIdentity | null, overrides: Record<string, unknown> = {}) {
  const actions = {
    setNumber: vi.fn().mockResolvedValue(null),
    clearNumber: vi.fn().mockResolvedValue(null),
    startVerification: vi.fn().mockResolvedValue(null),
    confirmCode: vi.fn().mockResolvedValue(null),
    setRichContext: vi.fn().mockResolvedValue(null),
    setDisabledDomains: vi.fn().mockResolvedValue(null),
    setCallMode: vi.fn().mockResolvedValue(null),
    refetch: vi.fn(),
  };
  useTelephonyIdentity.mockReturnValue({
    identity: value,
    isLoading: false,
    isUnavailable: false,
    isBusy: false,
    codeExpiresInSeconds: null,
    ...actions,
    ...overrides,
  });
  return actions;
}

describe('TelephonyIdentitySection', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    operator.offered = true;
  });

  describe('under the operator switch', () => {
    beforeEach(() => {
      operator.offered = false;
    });

    it('keeps the stored number readable and removable, and offers nothing else', async () => {
      // The number is the person's record; declaring one, verifying it by a
      // call and tuning owner calls are the capability the switch closed.
      const actions = mockHook(identity({ verified: true }));
      const { user } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);

      const field = screen.getByRole('textbox', {
        name: 'settings.telephony.identity.number_label',
      });
      expect(field).toHaveValue('+33612345678');
      expect(field).toHaveAttribute('readonly');
      expect(screen.queryByRole('button', { name: 'common.save' })).not.toBeInTheDocument();
      expect(
        screen.queryByRole('button', { name: 'settings.telephony.identity.verify_by_call' })
      ).not.toBeInTheDocument();
      expect(
        screen.queryByText('settings.telephony.identity.call_mode.label')
      ).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: 'settings.telephony.identity.remove' }));

      expect(actions.clearNumber).toHaveBeenCalledTimes(1);
      expect(actions.setNumber).not.toHaveBeenCalled();
    });

    it('says why a removal was refused', async () => {
      mockHook(identity(), { clearNumber: vi.fn().mockResolvedValue('refused') });
      const { user } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);

      await user.click(screen.getByRole('button', { name: 'settings.telephony.identity.remove' }));

      expect(await screen.findByText('refused')).toBeInTheDocument();
    });

    it('renders nothing where no number is stored', () => {
      mockHook(identity({ phone_number: null }));
      const { container } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);

      expect(container).toBeEmptyDOMElement();
    });
  });

  it('renders nothing when the feature is off', () => {
    mockHook(null, { isUnavailable: true });
    const { container } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);
    expect(container).toBeEmptyDOMElement();
  });

  it('shows the declared number whole, in a tel field', () => {
    mockHook(identity());
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);
    const field = screen.getByRole('textbox', { name: 'settings.telephony.identity.number_label' });
    expect(field).toHaveValue('+33612345678');
    expect(field).toHaveAttribute('inputmode', 'tel');
    expect(field).toHaveAttribute('autocomplete', 'tel');
  });

  it('preserves an unsent focused number when a confirmed native change refreshes identity', async () => {
    mockHook(identity());
    const { rerender } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);
    const field = screen.getByRole('textbox', { name: 'settings.telephony.identity.number_label' });
    await userEvent.clear(field);
    await userEvent.type(field, '+33699999999');
    mockHook(identity({ phone_number: null, verified: false, verification_pending: false }));
    rerender(<TelephonyIdentitySection lng="fr" />);
    expect(field).toHaveValue('+33699999999');
    expect(field).toHaveFocus();
    expect(field).not.toBeDisabled();
  });

  it('saves what was typed and shows the backend sentence when refused', async () => {
    const actions = mockHook(identity({ phone_number: null }));
    actions.setNumber.mockResolvedValueOnce('Ce numéro n’est pas un numéro de téléphone valide.');
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const field = screen.getByRole('textbox', { name: 'settings.telephony.identity.number_label' });
    await userEvent.type(field, 'Marie');
    await userEvent.click(screen.getByRole('button', { name: 'common.save' }));

    expect(actions.setNumber).toHaveBeenCalledWith('Marie');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Ce numéro n’est pas un numéro de téléphone valide.'
    );
    expect(field).toHaveAttribute('aria-invalid', 'true');
  });

  it('offers the verification call while the number is unverified', async () => {
    const actions = mockHook(identity());
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    expect(
      screen.queryByRole('textbox', { name: 'settings.telephony.identity.code_label' })
    ).not.toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.telephony.identity.verify_by_call' })
    );

    expect(actions.startVerification).toHaveBeenCalledTimes(1);
  });

  it('asks for the code only while a verification is pending, then confirms it', async () => {
    const actions = mockHook(identity({ verification_pending: true }), {
      codeExpiresInSeconds: 600,
    });
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const code = screen.getByRole('textbox', { name: 'settings.telephony.identity.code_label' });
    expect(code).toHaveAttribute('inputmode', 'numeric');
    expect(code).toHaveAttribute('autocomplete', 'one-time-code');
    await userEvent.type(code, '4719');
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.telephony.identity.confirm_code' })
    );

    await waitFor(() => expect(actions.confirmCode).toHaveBeenCalledWith('4719'));
  });

  it('says the number is verified and keeps no verification button', () => {
    mockHook(identity({ verified: true, verified_at: '2026-09-16T10:00:00Z' }));
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    expect(screen.getByText('settings.telephony.identity.verified')).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'settings.telephony.identity.verify_by_call' })
    ).not.toBeInTheDocument();
  });

  it('the context switch is a switch with a translated name and persists', async () => {
    const actions = mockHook(direct({ verified: true }));
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const toggle = screen.getByRole('switch', {
      name: 'settings.telephony.identity.rich_context_label',
    });
    expect(toggle).toBeChecked();
    await userEvent.click(toggle);

    expect(actions.setRichContext).toHaveBeenCalledWith(false);
  });

  it('offers one switch per domain the phone may read, on unless switched off', async () => {
    // Lot 8: the server publishes the domains it offers and the ones the
    // person switched off; the memories domain wears its own name.
    const actions = mockHook(direct({ disabled_domains: ['email'] }));
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const email = screen.getByRole('switch', { name: 'treatments.domains.email' });
    const event = screen.getByRole('switch', { name: 'treatments.domains.event' });
    const memory = screen.getByRole('switch', {
      name: 'settings.telephony.identity.domain_memory',
    });
    expect(email).not.toBeChecked();
    expect(event).toBeChecked();
    expect(memory).toBeChecked();

    await userEvent.click(event);
    expect(actions.setDisabledDomains).toHaveBeenLastCalledWith(['email', 'event']);
    await userEvent.click(email);
    expect(actions.setDisabledDomains).toHaveBeenLastCalledWith([]);
  });

  it('keeps a choice made about a domain this instance does not serve today', async () => {
    // The server lists the domains a voice lookup reads HERE: a family the
    // deployment unmounted (Media, News) is no row. What the person chose about
    // it is their record: another toggle must not erase it, or the domain would
    // come back switched on the day the family is mounted again.
    const actions = mockHook(direct({ disabled_domains: ['film', 'email'] }));
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    expect(
      screen.queryByRole('switch', { name: 'treatments.domains.film' })
    ).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('switch', { name: 'treatments.domains.event' }));
    expect(actions.setDisabledDomains).toHaveBeenLastCalledWith(['film', 'email', 'event']);
    await userEvent.click(screen.getByRole('switch', { name: 'treatments.domains.email' }));
    expect(actions.setDisabledDomains).toHaveBeenLastCalledWith(['film']);
  });

  it('names the search of what was said apart from what LIA remembers', () => {
    // Two domains a person would both call « memory »: `context` holds what LIA
    // remembers, `memory` the search of past exchanges. The register's label for
    // the second (« long-term memory ») would name the first one's matter.
    mockHook(direct({ available_domains: ['context', 'memory'] }));
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    expect(
      screen.getByRole('switch', { name: 'settings.telephony.identity.domain_memory' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('switch', { name: 'settings.telephony.identity.domain_exchanges' })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('switch', { name: 'treatments.domains.memory' })
    ).not.toBeInTheDocument();
  });

  it('removing the number asks nothing else of the hook', async () => {
    const actions = mockHook(identity());
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    await userEvent.click(
      screen.getByRole('button', { name: 'settings.telephony.identity.remove' })
    );

    expect(actions.clearNumber).toHaveBeenCalledTimes(1);
  });

  it('hands the focus to Save when the removed number takes Remove off the screen', async () => {
    const restore = emulateChromeBlur();
    try {
      const actions = mockHook(identity());
      const { rerender } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);
      const remove = screen.getByRole('button', { name: 'settings.telephony.identity.remove' });
      await userEvent.click(remove);
      expect(actions.clearNumber).toHaveBeenCalledTimes(1);

      mockHook(identity({ phone_number: null }), { ...actions });
      rerender(<TelephonyIdentitySection lng="fr" />);
      await act(async () => {});

      expect(remove).not.toBeInTheDocument();
      const save = screen.getByRole('button', { name: 'common.save' });
      expect(save).toHaveFocus();
      // Nothing to save: refused, said, never disabled.
      expect(save).toHaveAttribute('aria-disabled', 'true');
      expect(save).not.toBeDisabled();
    } finally {
      restore();
    }
  });

  it('hands the focus to the code form when the call is placed', async () => {
    const restore = emulateChromeBlur();
    try {
      const actions = mockHook(identity());
      const { rerender } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);
      const verify = screen.getByRole('button', {
        name: 'settings.telephony.identity.verify_by_call',
      });
      await userEvent.click(verify);
      expect(actions.startVerification).toHaveBeenCalledTimes(1);

      mockHook(identity({ verification_pending: true }), {
        ...actions,
        codeExpiresInSeconds: 600,
      });
      rerender(<TelephonyIdentitySection lng="fr" />);
      await act(async () => {});

      expect(verify).not.toBeInTheDocument();
      // Never the code field, where typing would begin unasked: the form's first button that acts.
      expect(
        screen.getByRole('button', { name: 'settings.telephony.identity.call_again' })
      ).toHaveFocus();
    } finally {
      restore();
    }
  });

  // --- the call mode (ADR-301) ----------------------------------------------

  it('offers Live and Live direct as one glyph list, Live by default, and persists the choice', async () => {
    const actions = mockHook(identity());
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const list = screen.getByRole('combobox', {
      name: 'settings.telephony.identity.call_mode.label',
    });
    expect(list).toHaveTextContent('settings.telephony.identity.call_mode.delegated');
    expect(list).not.toBeDisabled();
    expect(screen.getByText('settings.telephony.identity.call_mode.help_delegated')).toBeTruthy();

    await userEvent.click(list);
    await userEvent.click(
      await screen.findByRole('option', { name: 'settings.telephony.identity.call_mode.direct' })
    );
    expect(actions.setCallMode).toHaveBeenCalledWith('direct');
  });

  it('under Live, the phone context switch is gone but the domain switches stay', async () => {
    // A Live call reads nothing itself, so the phone's rich-context switch
    // has no object; the DOMAIN switches govern every direct voice surface —
    // the browser's direct session reads them too (ADR-300 wave 4) — and a
    // person on Live must still be able to tune them (ADR-301 review).
    const actions = mockHook(identity({ disabled_domains: ['event'] }));
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    expect(
      screen.queryByRole('switch', { name: 'settings.telephony.identity.rich_context_label' })
    ).toBeNull();
    const email = screen.getByRole('switch', { name: 'treatments.domains.email' });
    expect(email).toBeChecked();
    expect(screen.getByRole('switch', { name: 'treatments.domains.event' })).not.toBeChecked();
    await userEvent.click(email);
    expect(actions.setDisabledDomains).toHaveBeenLastCalledWith(['email', 'event']);
  });

  it('while a change is saved, the call mode list stays focusable and does not open', async () => {
    const actions = mockHook(identity(), { isBusy: true });
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const list = screen.getByRole('combobox', {
      name: 'settings.telephony.identity.call_mode.label',
    });
    expect(list).toHaveAttribute('aria-busy', 'true');
    expect(list).not.toBeDisabled();
    await userEvent.click(list);
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(actions.setCallMode).not.toHaveBeenCalled();
  });

  it('while a change is saved, a domain switch stays focusable and ignores a toggle', async () => {
    // A switch that disables itself while it saves its own change hands the focus to the page.
    const actions = mockHook(identity(), { isBusy: true });
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const email = screen.getByRole('switch', { name: 'treatments.domains.email' });
    expect(email).toHaveAttribute('aria-busy', 'true');
    expect(email).not.toBeDisabled();
    email.focus();
    await userEvent.click(email);

    expect(email).toHaveFocus();
    expect(actions.setDisabledDomains).not.toHaveBeenCalled();
  });

  it('while a change is saved, the number field and its buttons keep the keyboard and send nothing', async () => {
    // A change none of these buttons started (a domain switch, the call mode): all refuse,
    // none says it is on its way.
    const actions = mockHook(identity(), { isBusy: true });
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    const field = screen.getByRole('textbox', { name: 'settings.telephony.identity.number_label' });
    expect(field).toHaveAttribute('readonly');
    expect(field).not.toBeDisabled();
    const buttons = [
      screen.getByRole('button', { name: 'common.save' }),
      screen.getByRole('button', { name: 'settings.telephony.identity.remove' }),
      screen.getByRole('button', { name: 'settings.telephony.identity.verify_by_call' }),
    ];
    for (const button of buttons) {
      expect(button).toHaveAttribute('aria-disabled', 'true');
      expect(button).not.toHaveAttribute('aria-busy');
      expect(button).not.toBeDisabled();
    }

    await userEvent.type(field, '{Enter}');
    expect(field).toHaveFocus();
    // The form's own guard refuses a submit that still arrives.
    const form = field.closest('form');
    if (!form) throw new Error('the number field sits in its form');
    fireEvent.submit(form);
    for (const button of buttons) await userEvent.click(button);

    expect(actions.setNumber).not.toHaveBeenCalled();
    expect(actions.clearNumber).not.toHaveBeenCalled();
    expect(actions.startVerification).not.toHaveBeenCalled();
  });

  it('while the number is saved, its Save alone says so, and every button refuses', async () => {
    const actions = mockHook(identity({ phone_number: '+33600000000' }));
    actions.setNumber.mockReturnValue(new Promise(() => {}));
    const { rerender } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);
    const save = screen.getByRole('button', { name: 'common.save' });

    await userEvent.click(save);
    expect(actions.setNumber).toHaveBeenCalledTimes(1);
    // The hook says the save is on its way.
    mockHook(identity({ phone_number: '+33600000000' }), { ...actions, isBusy: true });
    rerender(<TelephonyIdentitySection lng="fr" />);

    expect(save).toHaveAttribute('aria-busy', 'true');
    expect(save).toHaveFocus();
    for (const name of [
      'settings.telephony.identity.remove',
      'settings.telephony.identity.verify_by_call',
    ]) {
      const other = screen.getByRole('button', { name });
      expect(other).toHaveAttribute('aria-disabled', 'true');
      expect(other).not.toHaveAttribute('aria-busy');
    }
    await userEvent.click(save);
    expect(actions.setNumber).toHaveBeenCalledTimes(1);
  });

  it('while a code is checked, its field and buttons keep the keyboard and send nothing more', async () => {
    const actions = mockHook(identity({ verification_pending: true }), {
      codeExpiresInSeconds: 600,
    });
    actions.confirmCode.mockReturnValue(new Promise(() => {}));
    const { rerender } = renderWithProviders(<TelephonyIdentitySection lng="fr" />);
    const code = screen.getByRole('textbox', { name: 'settings.telephony.identity.code_label' });
    await userEvent.type(code, '4719{Enter}');
    expect(actions.confirmCode).toHaveBeenCalledExactlyOnceWith('4719');

    // The hook says the check is on its way.
    mockHook(identity({ verification_pending: true }), {
      ...actions,
      isBusy: true,
      codeExpiresInSeconds: 600,
    });
    rerender(<TelephonyIdentitySection lng="fr" />);

    expect(code).toHaveAttribute('readonly');
    expect(code).not.toBeDisabled();
    expect(code).toHaveFocus();
    const confirm = screen.getByRole('button', {
      name: 'settings.telephony.identity.confirm_code',
    });
    const again = screen.getByRole('button', { name: 'settings.telephony.identity.call_again' });
    // Enter pressed Confirm: it alone says the check is on its way.
    expect(confirm).toHaveAttribute('aria-busy', 'true');
    expect(again).not.toHaveAttribute('aria-busy');
    for (const button of [confirm, again]) {
      expect(button).toHaveAttribute('aria-disabled', 'true');
      expect(button).not.toBeDisabled();
    }

    await userEvent.type(code, '{Enter}');
    const form = code.closest('form');
    if (!form) throw new Error('the code field sits in its form');
    fireEvent.submit(form);
    for (const button of [confirm, again]) await userEvent.click(button);

    expect(actions.confirmCode).toHaveBeenCalledTimes(1);
    expect(actions.startVerification).not.toHaveBeenCalled();
  });

  it('when Live cannot run here, the list is disabled and says which mode a call will run', () => {
    mockHook(
      identity({
        call_mode: 'delegated',
        call_mode_effective: 'direct',
        live_available: false,
        live_unavailable_reason: 'callback_not_public',
      })
    );
    renderWithProviders(<TelephonyIdentitySection lng="fr" />);

    expect(
      screen.getByRole('combobox', { name: 'settings.telephony.identity.call_mode.label' })
    ).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent(
      'settings.telephony.identity.call_mode.unavailable'
    );
    // The call runs direct, so the direct panels are drawn.
    expect(
      screen.getByRole('switch', { name: 'settings.telephony.identity.rich_context_label' })
    ).toBeTruthy();
  });
});
