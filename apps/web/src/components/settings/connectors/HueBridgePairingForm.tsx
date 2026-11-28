'use client';

/**
 * Philips Hue Bridge pairing form component.
 *
 * Multi-step wizard for connecting a Hue Bridge:
 * 1. Mode selection (local vs remote)
 * 2. Bridge discovery (local mode)
 * 3. Press-link pairing with countdown
 * 4. Success confirmation
 */

import { Lightbulb, Loader2, Radio, Wifi } from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/button';
import { OptionCard } from '@/components/ui/option-card';

import type { Language } from '@/i18n/settings';

import { useHueConnect } from './hooks/useHueConnect';

interface HueBridgePairingFormProps {
  lng: Language;
  onSuccess?: () => void;
  onCancel?: () => void;
}

export function HueBridgePairingForm({
  lng: _lng,
  onSuccess,
  onCancel,
}: HueBridgePairingFormProps) {
  const { t } = useTranslation();
  const {
    step,
    bridges,
    selectedBridge,
    isLoading,
    isPairing,
    countdown,
    error,
    setSelectedBridge,
    discoverBridges,
    startPairing,
    pairBridge,
    connectRemote,
    reset,
  } = useHueConnect({ onSuccess });

  return (
    <div className="space-y-4">
      {/* Step 1: Mode Selection */}
      {step === 'mode' && (
        <div className="space-y-3">
          <h4 className="text-sm font-medium text-foreground">
            {t('settings.connectors.hue.mode_select')}
          </h4>
          {/* Busy, never disabled: the card the click landed on keeps the keyboard. */}
          <OptionCard
            surface="primary"
            aria-disabled={isLoading || undefined}
            onClick={() => {
              if (!isLoading) void discoverBridges();
            }}
            icon={<Wifi />}
            title={t('settings.connectors.hue.mode_local')}
            description={t('settings.connectors.hue.mode_local_desc')}
            trail={isLoading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
          />
          <OptionCard
            surface="primary"
            aria-disabled={isLoading || undefined}
            onClick={() => {
              if (!isLoading) void connectRemote();
            }}
            icon={<Radio />}
            title={t('settings.connectors.hue.mode_remote')}
            description={t('settings.connectors.hue.mode_remote_desc')}
          />
        </div>
      )}

      {/* Step 2: Bridge Discovery */}
      {step === 'discover' && (
        <div className="space-y-3">
          <h4 className="text-sm font-medium text-foreground">
            {t('settings.connectors.hue.select_bridge')}
          </h4>
          {bridges.map(bridge => (
            <OptionCard
              surface="primary"
              key={bridge.id}
              selected={selectedBridge === bridge.internalipaddress}
              onClick={() => setSelectedBridge(bridge.internalipaddress)}
              icon={<Lightbulb />}
              title={bridge.internalipaddress}
              description={`ID: ${bridge.id}`}
            />
          ))}
          {selectedBridge && (
            <Button className="w-full" onClick={startPairing}>
              {t('settings.connectors.hue.press_button')}
            </Button>
          )}
        </div>
      )}

      {/* Step 3: Press-Link Pairing */}
      {step === 'pair' && selectedBridge && (
        <div className="space-y-4 text-center">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-primary/10">
            <Lightbulb className="h-8 w-8 animate-pulse text-primary" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-medium text-foreground">
              {t('settings.connectors.hue.press_button')}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {t('settings.connectors.hue.press_button_desc')}
            </p>
          </div>
          <div className="text-2xl font-bold text-primary">
            {t('settings.connectors.hue.pairing_countdown', {
              seconds: countdown,
            })}
          </div>
          <Button
            className="w-full"
            onClick={() => pairBridge(selectedBridge)}
            disabled={countdown === 0}
            isLoading={isPairing}
          >
            {t('settings.connectors.hue.pair_button')}
          </Button>
        </div>
      )}

      {/* Step 4: Success */}
      {step === 'success' && (
        <div className="space-y-3 text-center">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-success/15">
            <Lightbulb className="h-8 w-8 text-success" aria-hidden="true" />
          </div>
          <p className="text-sm font-medium text-success">
            {t('settings.connectors.hue.pairing_success')}
          </p>
        </div>
      )}

      {/* Error display */}
      {error && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}

      {/* Cancel / Back button */}
      {step !== 'success' && (
        <Button variant="outline" className="w-full" onClick={step === 'mode' ? onCancel : reset}>
          {step === 'mode' ? t('common.cancel') : t('common.back')}
        </Button>
      )}
    </div>
  );
}
