/**
 * TelephonyConnectorForm — the single-screen wizard.
 *
 * Accessible names for the secret fields (audit F012/F045): the apiKey and
 * webhookSecret inputs used a placeholder as their only name — invisible to
 * voice control, dropped once the field has a value. Both must be reachable
 * via an associated <label>. The form is single-screen: every section renders
 * at once, and `activated` switches to the success view.
 *
 * And the provider choice (ADR-393): one provider phones for an account; the
 * form shows the webhook step only where the person sets the webhook by hand,
 * and says what a provider whose agent runs a published version asks of them.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { TELEPHONY_PROVIDERS, telephonyProviderOf } from '@/lib/telephony/providers';

import { TelephonyConnectorForm } from '../TelephonyConnectorForm';

import type { useTelephony } from '../hooks/useTelephony';

type TelephonyState = ReturnType<typeof useTelephony>;

const { mockUseTelephony } = vi.hoisted(() => ({ mockUseTelephony: vi.fn() }));

// The key stands for the sentence; an interpolated brand is shown beside it so
// a test can read WHICH provider a sentence was rendered for.
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, values?: { provider?: string }) =>
      values?.provider ? `${key}[${values.provider}]` : key,
  }),
}));

vi.mock('../hooks/useTelephony', () => ({
  useTelephony: mockUseTelephony,
  buildTelephonyWebhookUrl: () => 'https://example.test/api/v1/telephony/webhook',
}));

const ELEVENLABS = TELEPHONY_PROVIDERS[0];
const FISH = telephonyProviderOf('fishaudio_telephony')!;

function telephonyState(overrides: Partial<TelephonyState> = {}): TelephonyState {
  return {
    provider: ELEVENLABS,
    setProvider: vi.fn(),
    apiKey: '',
    setApiKey: vi.fn(),
    numbers: [],
    selectedNumberId: null,
    setSelectedNumberId: vi.fn(),
    webhookSecret: '',
    setWebhookSecret: vi.fn(),
    isValidating: false,
    isActivating: false,
    activated: false,
    canActivate: false,
    error: null,
    validateKey: vi.fn(),
    activate: vi.fn(),
    reset: vi.fn(),
    ...overrides,
  };
}

beforeEach(() => {
  mockUseTelephony.mockReset();
});

describe('TelephonyConnectorForm — labelled secret fields', () => {
  it('associates a label with the API key input', () => {
    mockUseTelephony.mockReturnValue(telephonyState());
    const { getByLabelText } = render(<TelephonyConnectorForm lng="fr" />);

    const input = getByLabelText('settings.connectors.telephony.step_key[ElevenLabs]');
    expect(input.tagName).toBe('INPUT');
    expect(input.getAttribute('type')).toBe('password');
  });

  it('associates a label with the webhook secret input', () => {
    mockUseTelephony.mockReturnValue(telephonyState());
    const { getByLabelText } = render(<TelephonyConnectorForm lng="fr" />);

    const input = getByLabelText('settings.connectors.telephony.secret_label');
    expect(input.tagName).toBe('INPUT');
    expect(input.getAttribute('type')).toBe('password');
  });

  it('keeps the copy-URL icon button named', () => {
    mockUseTelephony.mockReturnValue(telephonyState());
    const { getByLabelText } = render(<TelephonyConnectorForm lng="fr" />);

    expect(getByLabelText('settings.connectors.telephony.copy_url').tagName).toBe('BUTTON');
  });

  it('switches to the success view once activated', () => {
    mockUseTelephony.mockReturnValue(telephonyState({ activated: true }));
    const { getByText, queryByLabelText } = render(<TelephonyConnectorForm lng="fr" />);

    expect(getByText('settings.connectors.telephony.activated')).toBeTruthy();
    expect(queryByLabelText('settings.connectors.telephony.step_key[ElevenLabs]')).toBeNull();
  });
});

describe('TelephonyConnectorForm — the provider', () => {
  it('offers every provider in a named group and marks the one chosen', () => {
    mockUseTelephony.mockReturnValue(telephonyState({ provider: FISH }));
    const { getByRole } = render(<TelephonyConnectorForm lng="fr" />);

    const group = getByRole('group', { name: 'settings.connectors.telephony.step_provider' });
    const choices = Array.from(group.querySelectorAll('button'));
    expect(choices.map(button => button.textContent)).toEqual(
      TELEPHONY_PROVIDERS.map(provider => provider.label)
    );
    expect(choices.map(button => button.getAttribute('aria-pressed'))).toEqual(['false', 'true']);
    // A choice never submits a surrounding form.
    expect(choices.every(button => button.getAttribute('type') === 'button')).toBe(true);
  });

  it('hands the chosen provider to the form, by pointer and by keyboard', async () => {
    const setProvider = vi.fn();
    mockUseTelephony.mockReturnValue(telephonyState({ setProvider }));
    const user = userEvent.setup();
    const { getByRole } = render(<TelephonyConnectorForm lng="fr" />);

    await user.click(getByRole('button', { name: 'Fish Audio' }));
    expect(setProvider).toHaveBeenLastCalledWith('fishaudio_telephony');

    getByRole('button', { name: 'ElevenLabs' }).focus();
    await user.keyboard('{Enter}');
    expect(setProvider).toHaveBeenLastCalledWith('elevenlabs_telephony');
  });

  it('names the chosen provider in every sentence that is about its account', () => {
    mockUseTelephony.mockReturnValue(telephonyState({ provider: FISH }));
    const { getByText, getByLabelText, getByPlaceholderText } = render(
      <TelephonyConnectorForm lng="fr" />
    );

    expect(getByText('settings.connectors.telephony.billing_notice[Fish Audio]')).toBeTruthy();
    expect(getByLabelText('settings.connectors.telephony.step_key[Fish Audio]')).toBeTruthy();
    expect(
      getByPlaceholderText('settings.connectors.telephony.key_placeholder[Fish Audio]')
    ).toBeTruthy();
    expect(getByText('settings.connectors.telephony.numbers_hint[Fish Audio]')).toBeTruthy();
  });

  it('asks for the webhook secret where the person sets the webhook by hand', () => {
    mockUseTelephony.mockReturnValue(telephonyState({ provider: ELEVENLABS }));
    const { getByText, getByLabelText, queryByText } = render(<TelephonyConnectorForm lng="fr" />);

    expect(
      getByText('settings.connectors.telephony.webhook_instructions[ElevenLabs]')
    ).toBeTruthy();
    expect(getByLabelText('settings.connectors.telephony.secret_label')).toBeTruthy();
    expect(getByText('https://example.test/api/v1/telephony/webhook')).toBeTruthy();
    expect(queryByText('settings.connectors.telephony.webhook_managed[ElevenLabs]')).toBeNull();
    expect(queryByText('settings.connectors.telephony.publish_notice[ElevenLabs]')).toBeNull();
  });

  it('asks for nothing where LIA writes the webhook, and says so', () => {
    mockUseTelephony.mockReturnValue(telephonyState({ provider: FISH }));
    const { getByText, queryByLabelText, queryByText } = render(
      <TelephonyConnectorForm lng="fr" />
    );

    // The step is still named: its absence would read as a step forgotten.
    expect(getByText('settings.connectors.telephony.step_webhook')).toBeTruthy();
    expect(getByText('settings.connectors.telephony.webhook_managed[Fish Audio]')).toBeTruthy();
    expect(queryByLabelText('settings.connectors.telephony.secret_label')).toBeNull();
    expect(queryByLabelText('settings.connectors.telephony.copy_url')).toBeNull();
    expect(queryByText('https://example.test/api/v1/telephony/webhook')).toBeNull();
  });

  it('says that a change on the portal must be published, where calls run a published version', () => {
    mockUseTelephony.mockReturnValue(telephonyState({ provider: FISH }));
    const { getByText } = render(<TelephonyConnectorForm lng="fr" />);

    expect(getByText('settings.connectors.telephony.publish_notice[Fish Audio]')).toBeTruthy();
  });
});
