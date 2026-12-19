'use client';

/**
 * Settings › External access (Audio Direct) (spec 2026-12-15 § 5.1): a key of its own lets the
 * person's device — the LIA companion, or any device that speaks a Live provider's wire — hold a
 * Live direct session of their account, as the app does.
 *
 * The section does one thing (owner decision 2026-12-15): it makes the key, shown once, lists
 * it, gives it a new secret and revokes it. No level, no option, no switch of its own: holding a
 * key is the consent, revoking it withdraws it — and the section says that whoever speaks to the
 * device speaks as the person. With the operator's external-access switch closed, the keys stay
 * listed and revocable and none is made (ADR-280). Making and rotating ask for a recent
 * re-authentication.
 */

import { useState } from 'react';
import { toast } from 'sonner';

import { StepUpDialog } from '@/components/auth/StepUpDialog';
import { IngestionApiPanel } from '@/components/ingestion/IngestionApiPanel';
import { refusalOf } from '@/components/settings/ExternalAccessKeyForm';
import { ExternalAudioAccessKeyRow } from '@/components/settings/ExternalAudioAccessKeyRow';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig } from '@/hooks/useAppConfig';
import {
  useExternalAudioAccess,
  type ExternalAudioAccessState,
} from '@/hooks/useExternalAudioAccess';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { externalAudioAccessActsOpen } from '@/lib/external-audio-access/availability';
import { KeyRound, Plus, Podcast } from '@/lib/icons';
import type { BaseSettingsProps } from '@/types/settings';
import type { ExternalAudioAccessView } from '@/types/external-audio-access';

export const EXTERNAL_AUDIO_ACCESS_SECTION = 'settings.external_audio_access';
const S = EXTERNAL_AUDIO_ACCESS_SECTION;
/** The longest device name the server keeps. */
const LABEL_MAX = 128;

/** What every part of the section is drawn from. */
interface PartProps {
  lng: Language;
  view: ExternalAudioAccessView;
  state: ExternalAudioAccessState;
  /** The operator's door: closed, no key is made nor given a new secret; the keys stay. */
  actsOpen: boolean;
}

function AddressAndSecret({ lng, view, state }: Omit<PartProps, 'actsOpen'>) {
  const { t } = useTranslation(lng);
  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      toast.success(t(`${S}.copied`));
    } catch {
      toast.error(t('common.copyFailed'));
    }
  }
  return (
    <>
      {/* The secret appears once: said to a screen reader as it arrives. */}
      <p role="status" className="sr-only">
        {state.secret ? t(`${S}.secret_label`) : ''}
      </p>
      <IngestionApiPanel
        endpoints={[
          {
            id: 'external-audio-access-url',
            label: t(`${S}.address_label`),
            url: view.live_url,
            hint: t(`${S}.address_hint`),
          },
        ]}
        labels={{
          copy: t('common.copy'),
          close: t('common.close'),
          show: t('common.show'),
          hide: t('common.hide'),
          secret: t(`${S}.secret_label`),
        }}
        secret={state.secret}
        onClearSecret={state.clearSecret}
        onCopy={value => void copy(value)}
      />
    </>
  );
}

function KeysList({ lng, view, state, actsOpen }: PartProps) {
  const { t } = useTranslation(lng);
  if (view.keys.length === 0) {
    return <p className="text-sm text-muted-foreground">{t(`${S}.keys_empty`)}</p>;
  }
  return (
    <ul className="divide-y divide-border" aria-label={t(`${S}.keys_title`)}>
      {view.keys.map(key => (
        <ExternalAudioAccessKeyRow
          key={key.id}
          lng={lng}
          entry={key}
          state={state}
          editable={actsOpen}
        />
      ))}
    </ul>
  );
}

function KeyForm({ lng, state }: { lng: Language; state: ExternalAudioAccessState }) {
  const { t } = useTranslation(lng);
  const [label, setLabel] = useState('');
  const [refusal, setRefusal] = useState<string | null>(null);
  const typed = label.trim().length > 0;
  return (
    <form
      className="space-y-4"
      onSubmit={async event => {
        event.preventDefault();
        if (!typed || state.acting) return;
        const result = await state.createKey(label.trim());
        setRefusal(result.done ? null : refusalOf(result.error));
        if (result.done) setLabel('');
      }}
    >
      <Input
        label={t(`${S}.label_label`)}
        placeholder={t(`${S}.label_placeholder`)}
        value={label}
        maxLength={LABEL_MAX}
        onChange={event => setLabel(event.target.value)}
      />
      {refusal && (
        <p role="alert" className="text-sm text-destructive">
          {t(`${S}.errors.${refusal}`)}
        </p>
      )}
      <Button
        type="submit"
        isLoading={state.acting}
        aria-disabled={!typed || state.acting || undefined}
      >
        {t(`${S}.create`)}
      </Button>
    </form>
  );
}

function ExternalAudioAccessBody({ lng, view, state, actsOpen }: PartProps) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-6" aria-busy={state.refreshing || undefined}>
      {!actsOpen && <p className="text-sm text-muted-foreground">{t(`${S}.capability_closed`)}</p>}
      <AddressAndSecret lng={lng} view={view} state={state} />
      <p className="text-sm text-muted-foreground">{t(`${S}.consent_note`)}</p>
      <div className="space-y-2">
        <h4 className="flex items-center gap-2 text-sm font-medium text-foreground">
          <KeyRound className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          {t(`${S}.keys_title`)}
        </h4>
        <KeysList lng={lng} view={view} state={state} actsOpen={actsOpen} />
      </div>
      {actsOpen && (
        <div className="space-y-2">
          <h4 className="flex items-center gap-2 text-sm font-medium text-foreground">
            <Plus className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {t(`${S}.create_title`)}
          </h4>
          <KeyForm lng={lng} state={state} />
        </div>
      )}
    </div>
  );
}

export function ExternalAudioAccessSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const actsOpen = externalAudioAccessActsOpen(config);
  const state = useExternalAudioAccess();
  let body;
  if (state.view) {
    body = (
      <ExternalAudioAccessBody lng={lng} view={state.view} state={state} actsOpen={actsOpen} />
    );
  } else if (state.error) {
    body = (
      <div className="flex items-center gap-3">
        <p className="text-sm text-muted-foreground">{t('common.error')}</p>
        <RetryButton
          type="button"
          size="sm"
          busy={state.loading}
          onRetry={() => void state.retry()}
        >
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else {
    body = <Skeleton className="h-40 w-full" label={t(`${S}.loading`)} />;
  }
  return (
    <SettingsSection
      value="external-audio-access"
      title={t('settings.external_audio_access.title')}
      description={t('settings.external_audio_access.description')}
      icon={Podcast}
    >
      {body}
      <StepUpDialog
        open={state.stepUp.open}
        onVerified={state.stepUp.onVerified}
        onCancel={state.stepUp.onCancel}
      />
    </SettingsSection>
  );
}
