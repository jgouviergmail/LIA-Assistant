'use client';

/**
 * Telephony connector — single-screen configuration.
 *
 * The whole setup is visible at once: the provider, the API key, the calling
 * number, the post-call webhook where the provider's is set by hand (URL +
 * HMAC secret), one Activate button. Only the number picker is intrinsically
 * progressive — the workspace numbers can only be listed after the key is
 * validated, so that section enables once "Validate key" succeeds (and
 * preselects when a single number exists). Calls are billed on the person's own
 * provider and telephony accounts (D-9) — surfaced as a notice.
 *
 * One provider phones for an account (ADR-393). What differs between them is
 * read from `lib/telephony/providers`: a provider whose webhook LIA writes on
 * the agent it creates asks for no webhook step at all, and one whose agent
 * runs a published version says so before the person edits it on its portal.
 */

import { Check, Copy, KeyRound, Phone } from '@/lib/icons';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { OptionCard } from '@/components/ui/option-card';

import type { Language } from '@/i18n/settings';
import { TELEPHONY_PROVIDERS } from '@/lib/telephony/providers';

import { buildTelephonyWebhookUrl, useTelephony } from './hooks/useTelephony';

interface TelephonyConnectorFormProps {
  lng: Language;
  onSuccess?: () => void;
  onCancel?: () => void;
}

export function TelephonyConnectorForm({
  lng: _lng,
  onSuccess,
  onCancel,
}: TelephonyConnectorFormProps) {
  const { t } = useTranslation();
  const {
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
  } = useTelephony({ onSuccess });

  const [copied, setCopied] = useState(false);
  const webhookUrl = buildTelephonyWebhookUrl();
  const numbersLoaded = numbers.length > 0;
  // The brand is a product name: interpolated, never translated.
  const brand = { provider: provider.label };

  const copyWebhookUrl = () => {
    void navigator.clipboard?.writeText(webhookUrl).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  if (activated) {
    return (
      <div className="space-y-3 text-center">
        <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-success/15">
          <Phone className="h-8 w-8 text-success" aria-hidden="true" />
        </div>
        <p className="text-sm font-medium text-success">
          {t('settings.connectors.telephony.activated')}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Section 0 — the provider. A key, its numbers and a webhook secret
          belong to ONE provider's workspace: choosing another starts again. */}
      <fieldset className="space-y-2">
        <legend className="mb-2 block text-sm font-medium text-foreground">
          {t('settings.connectors.telephony.step_provider')}
        </legend>
        <div className="flex gap-2">
          {TELEPHONY_PROVIDERS.map(option => (
            <FilterChip
              key={option.connectorType}
              className="flex-1"
              active={option.connectorType === provider.connectorType}
              label={option.label}
              onToggle={() => setProvider(option.connectorType)}
            />
          ))}
        </div>
      </fieldset>

      {/* Billing notice */}
      <div className="rounded-lg border border-warning/30 bg-warning/10 p-3 text-xs text-foreground">
        {t('settings.connectors.telephony.billing_notice', brand)}
      </div>

      {/* Section 1 — API key + inline validation */}
      <div className="space-y-3">
        <Label htmlFor="telephony-api-key">
          {t('settings.connectors.telephony.step_key', brand)}
        </Label>
        <div className="flex gap-2">
          <div className="relative min-w-0 flex-1">
            <KeyRound
              className="pointer-events-none absolute left-3 top-1/2 z-10 h-4 w-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              id="telephony-api-key"
              type="password"
              value={apiKey}
              onChange={e => setApiKey(e.target.value)}
              placeholder={t('settings.connectors.telephony.key_placeholder', brand)}
              className="pl-9"
            />
          </div>
          <Button
            className="shrink-0"
            onClick={validateKey}
            disabled={apiKey.trim().length < 8}
            isLoading={isValidating}
          >
            {t('settings.connectors.telephony.validate_key')}
          </Button>
        </div>
      </div>

      {/* Section 2 — calling number (enables once the key is validated) */}
      <div className="space-y-2">
        <span className="block text-sm font-medium text-foreground">
          {t('settings.connectors.telephony.step_number')}
        </span>
        {numbersLoaded ? (
          numbers.map(number => (
            <OptionCard
              surface="primary"
              key={number.phone_number_id}
              selected={selectedNumberId === number.phone_number_id}
              onClick={() => setSelectedNumberId(number.phone_number_id)}
              icon={<Phone />}
              title={number.phone_number}
              description={number.provider || undefined}
            />
          ))
        ) : (
          <p className="rounded-lg border border-dashed p-3 text-xs text-muted-foreground">
            {t('settings.connectors.telephony.numbers_hint', brand)}
          </p>
        )}
      </div>

      {/* Section 3 — the post-call webhook. Set by hand on the provider's
          portal (URL visible from the start, secret pasted here), or written
          by LIA on the agent it creates: then there is nothing to do, and the
          form says so rather than leaving the person to look for the step. */}
      {provider.webhookSetByPerson ? (
        <div className="space-y-2">
          <span className="block text-sm font-medium text-foreground">
            {t('settings.connectors.telephony.step_webhook')}
          </span>
          <p className="text-xs text-muted-foreground">
            {t('settings.connectors.telephony.webhook_instructions', brand)}
          </p>
          <div className="flex items-center gap-2 rounded-lg border bg-card p-2">
            <code className="flex-1 truncate text-xs text-foreground">{webhookUrl}</code>
            <Button
              variant="ghost"
              size="icon"
              className="shrink-0"
              onClick={copyWebhookUrl}
              aria-label={t('settings.connectors.telephony.copy_url')}
            >
              {copied ? (
                <Check className="h-4 w-4 text-success" aria-hidden="true" />
              ) : (
                <Copy className="h-4 w-4" aria-hidden="true" />
              )}
            </Button>
          </div>
          <Input
            id="telephony-webhook-secret"
            label={t('settings.connectors.telephony.secret_label')}
            type="password"
            value={webhookSecret}
            onChange={e => setWebhookSecret(e.target.value)}
            placeholder={t('settings.connectors.telephony.secret_placeholder')}
          />
        </div>
      ) : (
        <div className="space-y-2">
          <span className="block text-sm font-medium text-foreground">
            {t('settings.connectors.telephony.step_webhook')}
          </span>
          <p className="text-xs text-muted-foreground">
            {t('settings.connectors.telephony.webhook_managed', brand)}
          </p>
        </div>
      )}

      {/* A provider whose agent runs its last PUBLISHED version: said before
          the person tunes the agent on its portal, not after a refused call. */}
      {provider.publishesVersions && (
        <p className="rounded-lg border bg-card p-3 text-xs text-muted-foreground">
          {t('settings.connectors.telephony.publish_notice', brand)}
        </p>
      )}

      {/* Single Activate button: named while busy, its words kept (audit F012/F045). */}
      <Button
        className="w-full"
        onClick={activate}
        disabled={!canActivate}
        isLoading={isActivating}
      >
        {t('settings.connectors.telephony.activate')}
      </Button>

      {/* Error display */}
      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}

      <Button variant="outline" className="w-full" onClick={onCancel}>
        {t('common.cancel')}
      </Button>
    </div>
  );
}
