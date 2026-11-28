/**
 * Hook for the per-user telephony connector single-screen form.
 *
 * The whole configuration is exposed at once (the provider, the person's own
 * key, the calling number and — where the provider's webhook is set by hand —
 * its signing secret); only the number list is intrinsically dependent: it can
 * only be fetched once the key is validated, so the number picker enables after
 * `validateKey`. Editing the key invalidates a previously loaded list (the
 * numbers belong to the old key's workspace), and choosing another provider
 * starts the form again: a key, its numbers and a secret belong to ONE
 * provider's workspace (ADR-393).
 *
 * Calls are billed on the person's own provider and telephony accounts (D-9).
 */

import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import apiClient from '@/lib/api-client';
import { logger } from '@/lib/logger';
import {
  DEFAULT_TELEPHONY_PROVIDER,
  telephonyProviderOf,
  type TelephonyProviderInfo,
} from '@/lib/telephony/providers';

export interface TelephonyPhoneNumber {
  phone_number_id: string;
  phone_number: string;
  provider?: string | null;
}

interface ValidateKeyResponse {
  is_valid: boolean;
  message: string;
  numbers: TelephonyPhoneNumber[];
}

interface ActivateResponse {
  status: string;
  agent_id: string;
  agent_phone_number_id: string;
}

interface UseTelephonyOptions {
  onSuccess?: () => void;
  onError?: (error: string) => void;
}

/**
 * Public URL the person pastes into the webhook configuration of a provider
 * whose post-call webhook is set by hand on its portal.
 */
export function buildTelephonyWebhookUrl(): string {
  const apiBaseUrl = process.env.NEXT_PUBLIC_API_URL || '';
  return `${apiBaseUrl}/api/v1/telephony/webhook`;
}

export function useTelephony({ onSuccess, onError }: UseTelephonyOptions = {}) {
  const { t } = useTranslation();
  const [provider, setProviderInfo] = useState<TelephonyProviderInfo>(DEFAULT_TELEPHONY_PROVIDER);
  const [apiKey, setApiKeyRaw] = useState('');
  const [numbers, setNumbers] = useState<TelephonyPhoneNumber[]>([]);
  const [selectedNumberId, setSelectedNumberId] = useState<string | null>(null);
  const [webhookSecret, setWebhookSecret] = useState('');
  const [isValidating, setIsValidating] = useState(false);
  const [isActivating, setIsActivating] = useState(false);
  const [activated, setActivated] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The validation whose answer this form still waits for. Editing the key or
  // choosing another provider LEAVES it: its answer speaks of another
  // workspace, and is dropped when it lands.
  const validation = useRef(0);

  const leaveValidation = useCallback(() => {
    validation.current += 1;
    setIsValidating(false);
  }, []);

  /** Editing the key invalidates the loaded numbers (they belong to the old key). */
  const setApiKey = useCallback(
    (value: string) => {
      setApiKeyRaw(value);
      leaveValidation();
      if (numbers.length > 0) {
        setNumbers([]);
        setSelectedNumberId(null);
      }
    },
    [numbers.length, leaveValidation]
  );

  /**
   * Choose the provider by its connector type. Another provider starts the
   * form again; the one already chosen, or a type this application does not
   * know, changes nothing.
   */
  const setProvider = useCallback(
    (connectorType: string) => {
      const chosen = telephonyProviderOf(connectorType);
      if (!chosen || chosen.connectorType === provider.connectorType) return;
      leaveValidation();
      setProviderInfo(chosen);
      setApiKeyRaw('');
      setNumbers([]);
      setSelectedNumberId(null);
      setWebhookSecret('');
      setError(null);
    },
    [provider.connectorType, leaveValidation]
  );

  const validateKey = useCallback(async () => {
    validation.current += 1;
    const asked = validation.current;
    setIsValidating(true);
    setError(null);
    try {
      const data = await apiClient.post<ValidateKeyResponse>('/telephony/connector/validate-key', {
        api_key: apiKey,
        provider: provider.connectorType,
      });
      if (asked !== validation.current) return;
      if (!data.is_valid) {
        setError(t('settings.connectors.telephony.invalid_key'));
        return;
      }
      const loaded = data.numbers || [];
      setNumbers(loaded);
      if (loaded.length === 0) {
        setError(t('settings.connectors.telephony.no_numbers', { provider: provider.label }));
        return;
      }
      // Single number: preselect it — nothing left to choose.
      if (loaded.length === 1) {
        setSelectedNumberId(loaded[0].phone_number_id);
      }
    } catch (err) {
      if (asked !== validation.current) return;
      const msg = err instanceof Error ? err.message : 'Validation failed';
      logger.error('Telephony key validation failed', err as Error, {
        component: 'useTelephony',
      });
      setError(msg);
      onError?.(msg);
    } finally {
      // Left meanwhile: the form already stopped waiting, and may be waiting
      // for a NEWER validation this one must not end.
      if (asked === validation.current) setIsValidating(false);
    }
  }, [apiKey, provider, t, onError]);

  const activate = useCallback(async () => {
    if (!selectedNumberId) return;
    setIsActivating(true);
    setError(null);
    try {
      const selected = numbers.find(n => n.phone_number_id === selectedNumberId);
      await apiClient.post<ActivateResponse>('/telephony/connector/activate', {
        api_key: apiKey,
        provider: provider.connectorType,
        agent_phone_number_id: selectedNumberId,
        // A secret is the person's only where they set the webhook by hand.
        ...(provider.webhookSetByPerson ? { webhook_secret: webhookSecret } : {}),
        caller_number_display: selected?.phone_number ?? null,
      });
      setActivated(true);
      onSuccess?.();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Activation failed';
      logger.error('Telephony activation failed', err as Error, { component: 'useTelephony' });
      setError(msg);
      onError?.(msg);
    } finally {
      setIsActivating(false);
    }
  }, [apiKey, provider, selectedNumberId, webhookSecret, numbers, onSuccess, onError]);

  const reset = useCallback(() => {
    validation.current += 1;
    setProviderInfo(DEFAULT_TELEPHONY_PROVIDER);
    setApiKeyRaw('');
    setNumbers([]);
    setSelectedNumberId(null);
    setWebhookSecret('');
    setError(null);
    setIsValidating(false);
    setIsActivating(false);
    setActivated(false);
  }, []);

  /** All fields ready — the single Activate button can be enabled. */
  const canActivate =
    apiKey.trim().length >= 8 &&
    numbers.length > 0 &&
    selectedNumberId !== null &&
    (!provider.webhookSetByPerson || webhookSecret.trim().length > 0) &&
    !isValidating &&
    !isActivating;

  return {
    provider,
    setProvider,
    apiKey,
    setApiKey,
    numbers,
    selectedNumberId,
    setSelectedNumberId,
    webhookSecret,
    setWebhookSecret,
    isValidating,
    isActivating,
    activated,
    canActivate,
    error,
    validateKey,
    activate,
    reset,
  };
}
