/**
 * useTelephony — the per-user telephony connector single-screen form hook.
 *
 * Covers the key-validation branches (valid / invalid / no numbers), the
 * single-number preselection, key-edit invalidation of loaded numbers, the
 * canActivate gate, the activate call payload, and reset. apiClient is a
 * default import → the mock provides `default`.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';

const h = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock('@/lib/api-client', () => ({
  default: { post: (...args: unknown[]) => h.post(...args) },
}));

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (k: string) => k }),
}));

import { useTelephony, buildTelephonyWebhookUrl } from '../useTelephony';

const NUMBERS = [{ phone_number_id: 'pn_1', phone_number: '+33600000000', provider: 'twilio' }];

const TWO_NUMBERS = [
  { phone_number_id: 'pn_1', phone_number: '+33600000000', provider: 'twilio' },
  { phone_number_id: 'pn_2', phone_number: '+33611111111', provider: 'twilio' },
];

beforeEach(() => {
  h.post.mockReset();
});

describe('useTelephony', () => {
  it('validates a key, loads numbers and preselects a single number', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });

    expect(h.post).toHaveBeenCalledWith('/telephony/connector/validate-key', {
      api_key: 'sk-testkey',
      provider: 'elevenlabs_telephony',
    });
    expect(result.current.numbers).toHaveLength(1);
    expect(result.current.selectedNumberId).toBe('pn_1'); // single → preselected
    expect(result.current.error).toBeNull();
  });

  it('does not preselect when several numbers are available', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: TWO_NUMBERS });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });

    expect(result.current.numbers).toHaveLength(2);
    expect(result.current.selectedNumberId).toBeNull();
  });

  it('surfaces an error for an invalid key', async () => {
    h.post.mockResolvedValueOnce({ is_valid: false, message: 'nope', numbers: [] });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-bad'));
    await act(async () => {
      await result.current.validateKey();
    });

    expect(result.current.numbers).toHaveLength(0);
    expect(result.current.error).toBe('settings.connectors.telephony.invalid_key');
  });

  it('surfaces an error when the workspace has no numbers', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: [] });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });

    expect(result.current.numbers).toHaveLength(0);
    expect(result.current.error).toBe('settings.connectors.telephony.no_numbers');
  });

  it('invalidates loaded numbers when the key is edited', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    expect(result.current.numbers).toHaveLength(1);

    act(() => result.current.setApiKey('sk-otherkey'));

    expect(result.current.numbers).toHaveLength(0);
    expect(result.current.selectedNumberId).toBeNull();
    expect(result.current.canActivate).toBe(false);
  });

  it('gates canActivate on key + number + secret', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS });
    const { result } = renderHook(() => useTelephony());

    expect(result.current.canActivate).toBe(false);

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    expect(result.current.canActivate).toBe(false); // secret still missing

    act(() => result.current.setWebhookSecret('whsec'));
    expect(result.current.canActivate).toBe(true);
  });

  it('activates with the selected number + webhook secret and calls onSuccess', async () => {
    h.post
      .mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS })
      .mockResolvedValueOnce({ status: 'active', agent_id: 'ag_1', agent_phone_number_id: 'pn_1' });
    const onSuccess = vi.fn();
    const { result } = renderHook(() => useTelephony({ onSuccess }));

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    act(() => {
      result.current.setWebhookSecret('whsec');
    });
    await act(async () => {
      await result.current.activate();
    });

    expect(h.post).toHaveBeenLastCalledWith('/telephony/connector/activate', {
      api_key: 'sk-testkey',
      provider: 'elevenlabs_telephony',
      agent_phone_number_id: 'pn_1',
      webhook_secret: 'whsec',
      caller_number_display: '+33600000000',
    });
    expect(result.current.activated).toBe(true);
    expect(onSuccess).toHaveBeenCalledOnce();
  });

  it('opens on the first provider, whose webhook the person sets by hand', () => {
    const { result } = renderHook(() => useTelephony());

    expect(result.current.provider.connectorType).toBe('elevenlabs_telephony');
    expect(result.current.provider.webhookSetByPerson).toBe(true);
  });

  it('asks the chosen provider about the key, and for its numbers', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setProvider('fishaudio_telephony'));
    act(() => result.current.setApiKey('fish-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });

    expect(h.post).toHaveBeenCalledWith('/telephony/connector/validate-key', {
      api_key: 'fish-testkey',
      provider: 'fishaudio_telephony',
    });
  });

  it('activates a provider whose webhook LIA writes with no secret, and sends none', async () => {
    h.post
      .mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS })
      .mockResolvedValueOnce({ status: 'active', agent_id: 'ag_1', agent_phone_number_id: 'pn_1' });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setProvider('fishaudio_telephony'));
    act(() => result.current.setApiKey('fish-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    // Nothing to paste: the key and a number are the whole form.
    expect(result.current.canActivate).toBe(true);
    await act(async () => {
      await result.current.activate();
    });

    expect(h.post).toHaveBeenLastCalledWith('/telephony/connector/activate', {
      api_key: 'fish-testkey',
      provider: 'fishaudio_telephony',
      agent_phone_number_id: 'pn_1',
      caller_number_display: '+33600000000',
    });
    expect(result.current.activated).toBe(true);
  });

  it('forgets a secret typed for another provider instead of sending it', async () => {
    h.post
      .mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS })
      .mockResolvedValueOnce({ status: 'active', agent_id: 'ag_1', agent_phone_number_id: 'pn_1' });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setWebhookSecret('whsec-of-elevenlabs'));
    act(() => result.current.setProvider('fishaudio_telephony'));
    act(() => result.current.setApiKey('fish-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    await act(async () => {
      await result.current.activate();
    });

    const [, body] = h.post.mock.calls.at(-1) as [string, Record<string, unknown>];
    expect(body).not.toHaveProperty('webhook_secret');
    expect(result.current.webhookSecret).toBe('');
  });

  it('forgets the key, its numbers and the selection when the provider changes', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    expect(result.current.selectedNumberId).toBe('pn_1');

    act(() => result.current.setProvider('fishaudio_telephony'));

    // A key and its numbers belong to ONE provider's workspace.
    expect(result.current.apiKey).toBe('');
    expect(result.current.numbers).toHaveLength(0);
    expect(result.current.selectedNumberId).toBeNull();
    expect(result.current.error).toBeNull();
    expect(result.current.canActivate).toBe(false);
  });

  it('keeps the form as it is when the provider already chosen is chosen again', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    act(() => result.current.setProvider('elevenlabs_telephony'));

    expect(result.current.apiKey).toBe('sk-testkey');
    expect(result.current.numbers).toHaveLength(1);
  });

  it('ignores a provider this application does not know', () => {
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setProvider('somebody_telephony'));

    expect(result.current.provider.connectorType).toBe('elevenlabs_telephony');
  });

  it('resets the whole form', async () => {
    h.post.mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS });
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    act(() => result.current.reset());

    expect(result.current.apiKey).toBe('');
    expect(result.current.numbers).toHaveLength(0);
    expect(result.current.activated).toBe(false);
  });

  it('returns to the first provider on a reset', () => {
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setProvider('fishaudio_telephony'));
    act(() => result.current.reset());

    expect(result.current.provider.connectorType).toBe('elevenlabs_telephony');
  });

  // A validation still in flight answers for the form it left: its numbers are
  // those of ANOTHER workspace, and the picker would offer a line the provider
  // or the key now on screen cannot dial from.
  function pendingValidation() {
    let answer: (value: unknown) => void = () => {};
    h.post.mockReturnValueOnce(
      new Promise(resolve => {
        answer = resolve;
      })
    );
    return (value: unknown) => answer(value);
  }

  it('drops the answer of a validation the person left for another provider', async () => {
    const answer = pendingValidation();
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    let validation: Promise<void> = Promise.resolve();
    act(() => {
      validation = result.current.validateKey();
    });
    act(() => result.current.setProvider('fishaudio_telephony'));
    await act(async () => {
      answer({ is_valid: true, message: 'ok', numbers: NUMBERS });
      await validation;
    });

    expect(result.current.provider.connectorType).toBe('fishaudio_telephony');
    expect(result.current.numbers).toEqual([]);
    expect(result.current.selectedNumberId).toBeNull();
    expect(result.current.error).toBeNull();
    // The form the person is on is not left waiting for an answer it dropped.
    expect(result.current.isValidating).toBe(false);
  });

  it('drops the answer of a validation whose key was edited meanwhile', async () => {
    const answer = pendingValidation();
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    let validation: Promise<void> = Promise.resolve();
    act(() => {
      validation = result.current.validateKey();
    });
    act(() => result.current.setApiKey('sk-anotherkey'));
    await act(async () => {
      answer({ is_valid: true, message: 'ok', numbers: NUMBERS });
      await validation;
    });

    expect(result.current.apiKey).toBe('sk-anotherkey');
    expect(result.current.numbers).toEqual([]);
    expect(result.current.selectedNumberId).toBeNull();
    expect(result.current.isValidating).toBe(false);
  });

  it('drops the refusal of a validation the person left, too', async () => {
    const answer = pendingValidation();
    const { result } = renderHook(() => useTelephony());

    act(() => result.current.setApiKey('sk-testkey'));
    let validation: Promise<void> = Promise.resolve();
    act(() => {
      validation = result.current.validateKey();
    });
    act(() => result.current.setProvider('fishaudio_telephony'));
    await act(async () => {
      answer({ is_valid: false, message: 'invalid', numbers: [] });
      await validation;
    });

    // « Invalid key » was said of a key this form no longer holds.
    expect(result.current.error).toBeNull();
  });

  it('says so when the validation request itself fails, and stops waiting', async () => {
    h.post.mockRejectedValueOnce(new Error('network down'));
    const onError = vi.fn();
    const { result } = renderHook(() => useTelephony({ onError }));

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });

    expect(result.current.error).toBe('network down');
    expect(onError).toHaveBeenCalledWith('network down');
    expect(result.current.isValidating).toBe(false);
    expect(result.current.numbers).toEqual([]);
  });

  it('drops the failure of a validation the person left, without a word', async () => {
    let fail: (reason: unknown) => void = () => {};
    h.post.mockReturnValueOnce(
      new Promise((_resolve, reject) => {
        fail = reject;
      })
    );
    const onError = vi.fn();
    const { result } = renderHook(() => useTelephony({ onError }));

    act(() => result.current.setApiKey('sk-testkey'));
    let validation: Promise<void> = Promise.resolve();
    act(() => {
      validation = result.current.validateKey();
    });
    act(() => result.current.setProvider('fishaudio_telephony'));
    await act(async () => {
      fail(new Error('network down'));
      await validation;
    });

    // The failure is another provider's: this form shows no error of its own.
    expect(result.current.error).toBeNull();
    expect(onError).not.toHaveBeenCalled();
  });

  it('says so when the activation fails, and lets the person try again', async () => {
    h.post
      .mockResolvedValueOnce({ is_valid: true, message: 'ok', numbers: NUMBERS })
      .mockRejectedValueOnce(new Error('provider refused'));
    const onError = vi.fn();
    const onSuccess = vi.fn();
    const { result } = renderHook(() => useTelephony({ onError, onSuccess }));

    act(() => result.current.setApiKey('sk-testkey'));
    await act(async () => {
      await result.current.validateKey();
    });
    act(() => result.current.setWebhookSecret('whsec'));
    await act(async () => {
      await result.current.activate();
    });

    expect(result.current.error).toBe('provider refused');
    expect(onError).toHaveBeenCalledWith('provider refused');
    expect(onSuccess).not.toHaveBeenCalled();
    expect(result.current.activated).toBe(false);
    // Nothing was lost: the same form can be submitted again.
    expect(result.current.isActivating).toBe(false);
    expect(result.current.canActivate).toBe(true);
  });
});

describe('buildTelephonyWebhookUrl', () => {
  it('appends the webhook path to the API base URL', () => {
    expect(buildTelephonyWebhookUrl().endsWith('/api/v1/telephony/webhook')).toBe(true);
  });
});
